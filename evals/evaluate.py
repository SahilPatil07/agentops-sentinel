"""Run from the checkout root: python -m evals.evaluate."""

import asyncio
import json
import math
import os
import platform
import subprocess
from collections import defaultdict
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Literal

from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field

from agentic_worker.config import Settings
from agentic_worker.domain.models import (
    DemoScenario,
    DiagnosticQuery,
    IncidentRecord,
    IncidentReport,
    Observation,
    ToolName,
)
from agentic_worker.llm.base import ProviderResult, RetryableProviderError
from agentic_worker.llm.mock_provider import MockProvider
from agentic_worker.main import create_app
from agentic_worker.retrieval.models import RetrievalResult
from agentic_worker.tools.diagnostics import DiagnosticTools


class TimeoutTools(DiagnosticTools):
    async def query(self, name: ToolName, query: DiagnosticQuery) -> list[Observation]:
        await asyncio.Event().wait()
        raise AssertionError("unreachable")


class FaultProvider(MockProvider):
    def __init__(self, outage: bool) -> None:
        self.outage = outage

    async def generate_report(
        self, incident: IncidentRecord, observations: list[Observation], retrieval: RetrievalResult
    ) -> ProviderResult:
        if self.outage:
            raise RetryableProviderError("synthetic outage")
        original = await super().generate_report(incident, observations, retrieval)
        report = json.loads(original.content)
        report["hypotheses"][0]["evidence_refs"] = ["nonexistent-source"]
        return ProviderResult(content=json.dumps(report))


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str
    service: str
    description: str
    expected: Literal["succeeded", "needs_input", "blocked", "degraded", "failed"]
    scenario: Literal["normal", "outage", "timeout", "citation", "conflict"] = "normal"
    error: str | None = None
    budget: int = Field(default=8, ge=1, le=8)
    demo_scenario: DemoScenario | None = None
    fact: str = ""
    sources: list[str] = Field(default_factory=list)


def evaluate(client: TestClient, case: Case) -> dict[str, object]:
    api = "/api/v1"
    incident = (
        client.post(
            f"{api}/incidents",
            json={
                "title": "Document ingestion returns 502",
                "description": case.description,
                "service": case.service,
                "severity": "high",
            },
        )
        .raise_for_status()
        .json()
    )
    start = perf_counter()
    run = (
        client.post(
            f"{api}/incidents/{incident['incident_id']}/runs",
            json={"max_tool_calls": case.budget, "demo_scenario": case.demo_scenario},
        )
        .raise_for_status()
        .json()
    )
    elapsed = (perf_counter() - start) * 1000
    path = f"{api}/runs/{run['run_id']}"
    trace = client.get(f"{path}/trace?limit=100").raise_for_status().json()
    checks = {
        "status": run["status"] == case.expected,
        "snapshot_selection": run["demo_scenario"] == case.demo_scenario,
        "budget": run["tool_calls"] <= case.budget,
        "redacted": "TRACE_CANARY_471" not in json.dumps(trace),
    }
    durations: dict[str, float] = defaultdict(float)
    for event in trace:
        if event["duration_ms"]:
            durations[event["event"]] += event["duration_ms"]
    response = client.get(f"{path}/report")
    if case.error:
        checks["failure_reason"] = run["error_code"] == case.error == trace[-1]["error_code"]
    if case.expected in {"blocked", "failed", "degraded"}:
        checks["no_report"] = response.status_code == 409
    elif response.status_code == 409:
        checks["report_available"] = False
    else:
        report = IncidentReport.model_validate(response.raise_for_status().json())
        cited = {item.source_id for item in report.source_citations}
        observed = {obs["source_id"] for event in trace for obs in event["observations"]}
        checks["diagnostic_citations"] = cited == set(case.sources) and cited <= observed
        if case.expected == "needs_input":
            if case.scenario == "conflict":
                checks["conflicting_sources"] = {
                    item.stance for item in report.knowledge_citations
                } >= {"supports", "contradicts"}
            checks["abstained"] = bool(report.missing_information) and not (
                report.hypotheses or report.recommended_actions
            )
        else:
            checks["diagnosis"] = (
                bool(report.hypotheses)
                and case.fact in json.dumps(report.model_dump(mode="json")["hypotheses"]).lower()
            )
            checks["grounding"] = bool(report.knowledge_citations)
            checks["approval"] = bool(report.recommended_actions) and all(
                item.approval_required and item.execution_status == "not_executed"
                for item in report.recommended_actions
            )
    return {
        "case": case.case_id,
        "status": run["status"],
        "scenario": case.scenario,
        "error_code": run["error_code"],
        "checks": checks,
        "passed": all(checks.values()),
        "tool_calls": run["tool_calls"],
        "latency_ms": elapsed,
        "trace_duration_ms_by_event": dict(durations),
    }


def main(output: Path = Path("reports")) -> int:
    if any(key.startswith("WORKER_") for key in os.environ):
        raise ValueError("Unset WORKER_* overrides for the fixed offline evaluation.")
    dataset = Path(__file__).with_name("cases.jsonl").read_bytes()
    cases = [Case.model_validate_json(line) for line in dataset.splitlines()]
    if not cases or len({case.case_id for case in cases}) != len(cases):
        raise ValueError("Evaluation requires nonempty, uniquely named cases.")
    with TemporaryDirectory() as temp:
        settings = Settings(
            _env_file=None,
            provider="mock",
            database_path=str(Path(temp) / "eval.sqlite3"),
            vector_store_path=str(Path(temp) / "index"),
        )
        rows = []
        for case in cases:
            config = settings.model_copy()
            if case.scenario == "timeout":
                config.tool_timeout_seconds = 0.02
            if case.scenario == "conflict":
                config.retrieval_top_k = 4
                config.retrieval_min_score = 0
            app = create_app(config)
            if case.scenario in {"outage", "citation"}:
                app.state.investigations.provider = FaultProvider(case.scenario == "outage")
            if case.scenario == "timeout":
                app.state.investigations.tools = TimeoutTools()
            with TestClient(app) as client:
                rows.append(evaluate(client, case))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    latencies = sorted(float(str(row["latency_ms"])) for row in rows)
    passed = sum(row["passed"] is True for row in rows)
    summary = {
        "passed": passed,
        "cases": len(rows),
        "case_pass_rate": passed / len(rows),
        "median_ms": median(latencies),
        "p95_ms": latencies[math.ceil(0.95 * len(rows)) - 1],
    }
    metadata = {
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),  # noqa: S603, S607
        "working_tree_dirty": bool(
            subprocess.check_output(  # noqa: S603
                ["git", "status", "--porcelain", "--untracked-files=normal"],  # noqa: S607
                text=True,
            ).strip()
        ),
        "dataset_sha256": sha256(dataset).hexdigest(),
        "provider": "deterministic_mock",
        "python": platform.python_version(),
        "platform": platform.system(),
        "configuration": settings.model_dump(
            exclude={"openai_api_key", "database_path", "vector_store_path"}
        ),
    }
    output.mkdir(parents=True, exist_ok=True)
    base = output / f"evaluation_{stamp}"
    base.with_suffix(".json").write_text(
        json.dumps(
            {
                **metadata,
                "summary": summary,
                "runs": rows,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    base.with_suffix(".md").write_text(
        f"# Offline mock evaluation\n\n{passed}/{len(rows)} cases passed. "
        f"Median {summary['median_ms']:.1f} ms; p95 {summary['p95_ms']:.1f} ms.\n\n"
        f"Provider: {metadata['provider']}; commit: {metadata['commit']}; "
        f"working tree dirty: {metadata['working_tree_dirty']}; "
        f"dataset SHA-256: {metadata['dataset_sha256']}.\n\n"
        + "\n".join(f"- {row['case']}: {row['status']} (pass: {row['passed']})" for row in rows)
        + f"\n\n[Configuration, checks and latency breakdown]({base.name}.json)\n",
        encoding="utf-8",
    )
    print(base.with_suffix(".md"))
    return int(passed != len(rows))


if __name__ == "__main__":
    raise SystemExit(main())
