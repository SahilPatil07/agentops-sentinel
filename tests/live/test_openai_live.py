import asyncio
import os
from datetime import UTC, datetime

import pytest
from pydantic import SecretStr

from agentic_worker.domain.models import IncidentRecord, IncidentReport
from agentic_worker.llm.openai_provider import OpenAIProvider
from agentic_worker.retrieval.models import RetrievalResult

LIVE_API_KEY = os.getenv("WORKER_OPENAI_API_KEY")
LIVE_ENABLED = os.getenv("WORKER_RUN_LIVE_PROVIDER_TESTS") == "1"

pytestmark = [
    pytest.mark.live_provider,
    pytest.mark.skipif(
        not LIVE_ENABLED or not LIVE_API_KEY,
        reason="Set WORKER_RUN_LIVE_PROVIDER_TESTS=1 and WORKER_OPENAI_API_KEY to opt in.",
    ),
]


def test_openai_live_structured_output() -> None:
    assert LIVE_API_KEY is not None
    provider = OpenAIProvider(
        api_key=SecretStr(LIVE_API_KEY),
        model=os.getenv("WORKER_OPENAI_MODEL", "gpt-4.1-mini"),
        max_output_tokens=2048,
    )
    incident = IncidentRecord(
        incident_id="inc_live_provider",
        title="Synthetic incident with insufficient evidence",
        description="No diagnostics or runbook evidence is available.",
        service="document-ingestion",
        severity="medium",
        created_at=datetime.now(UTC),
    )

    result = asyncio.run(provider.generate_report(incident, [], RetrievalResult()))
    report = IncidentReport.model_validate_json(result.content)
    assert report.status == "needs_input"
    assert report.recommended_actions == []
