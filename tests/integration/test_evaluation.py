import json
from pathlib import Path

import pytest

from evals.evaluate import main


def test_offline_benchmark_reports_and_redacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("WORKER_DATABASE_PATH")
    monkeypatch.delenv("WORKER_VECTOR_STORE_PATH")
    assert main(tmp_path) == 0
    (raw,) = tmp_path.glob("evaluation_*.json")
    payload = raw.read_text(encoding="utf-8")
    results = json.loads(payload)
    assert "TRACE_CANARY_471" not in payload
    assert results["summary"]["passed"] == len(results["runs"]) == 9
    assert results["summary"]["median_ms"] <= results["summary"]["p95_ms"]
    markdown = raw.with_suffix(".md").read_text(encoding="utf-8")
    assert raw.name in markdown
    assert results["commit"] in markdown
    assert results["dataset_sha256"] in markdown
    assert f"working tree dirty: {results['working_tree_dirty']}" in markdown
