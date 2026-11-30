import asyncio
import json
import logging
from datetime import UTC, datetime

import httpx
import pytest
from pydantic import SecretStr

from agentic_worker.domain.models import IncidentRecord, IncidentReport
from agentic_worker.llm.base import ProviderError, RetryableProviderError
from agentic_worker.llm.openai_provider import OpenAIProvider
from agentic_worker.retrieval.models import RetrievalResult


def test_openai_provider_returns_validated_report_and_usage(
    caplog: pytest.LogCaptureFixture,
) -> None:
    captured_request: dict[str, object] = {}
    report = IncidentReport(
        summary="There is insufficient evidence to identify a cause.",
        status="needs_input",
        observed_facts=[],
        hypotheses=[],
        missing_information=["Provide diagnostic and runbook evidence."],
        recommended_actions=[],
        source_citations=[],
        limitations=["Provider output requires workflow evidence validation."],
    )

    def handler(request: httpx.Request) -> httpx.Response:
        captured_request.update(json.loads(request.content))
        assert request.headers["authorization"] == "Bearer phase-4-secret"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": report.model_dump_json()}}],
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 7,
                    "total_tokens": 19,
                },
            },
        )

    provider = OpenAIProvider(
        api_key=SecretStr("phase-4-secret"),
        model="gpt-4.1-mini",
        max_output_tokens=1024,
        transport=httpx.MockTransport(handler),
    )
    incident = IncidentRecord(
        incident_id="inc_provider_test",
        title="Synthetic incident",
        description="Evidence is incomplete.",
        service="document-ingestion",
        severity="high",
        created_at=datetime.now(UTC),
    )

    with caplog.at_level(logging.DEBUG):
        result = asyncio.run(provider.generate_report(incident, [], RetrievalResult()))

    assert IncidentReport.model_validate_json(result.content) == report
    assert result.usage is not None
    assert result.usage.input_tokens == 12
    assert result.usage.output_tokens == 7
    assert result.usage.total_tokens == 19
    assert captured_request["model"] == "gpt-4.1-mini"
    response_format = captured_request["response_format"]
    assert isinstance(response_format, dict)
    schema = response_format["json_schema"]["schema"]
    for node in [schema, *schema["$defs"].values()]:
        if node.get("type") == "object":
            assert set(node["required"]) == set(node["properties"])
            assert node["additionalProperties"] is False
    assert "phase-4-secret" not in caplog.text


@pytest.mark.parametrize(
    ("status_code", "error_type"),
    [
        (401, ProviderError),
        (429, RetryableProviderError),
        (500, RetryableProviderError),
    ],
)
def test_openai_http_errors_are_classified_without_response_details(
    status_code: int, error_type: type[ProviderError]
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json={"error": {"message": "private-upstream-value"}})

    provider = OpenAIProvider(
        api_key=SecretStr("phase-4-secret"),
        model="gpt-4.1-mini",
        max_output_tokens=1024,
        transport=httpx.MockTransport(handler),
    )
    incident = IncidentRecord(
        incident_id="inc_provider_error",
        title="Synthetic incident",
        description="Evidence is incomplete.",
        service="document-ingestion",
        severity="high",
        created_at=datetime.now(UTC),
    )

    with pytest.raises(error_type) as captured:
        asyncio.run(provider.generate_report(incident, [], RetrievalResult()))
    assert "private-upstream-value" not in str(captured.value)
    assert "phase-4-secret" not in str(captured.value)
