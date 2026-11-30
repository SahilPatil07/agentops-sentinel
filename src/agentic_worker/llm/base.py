from dataclasses import dataclass
from typing import Protocol

from agentic_worker.domain.models import IncidentRecord, ModelUsage, Observation
from agentic_worker.retrieval.models import RetrievalResult


@dataclass(frozen=True, slots=True)
class ProviderResult:
    content: str
    usage: ModelUsage | None = None


class ProviderError(Exception):
    pass


class RetryableProviderError(ProviderError):
    pass


class ReportProvider(Protocol):
    provider_name: str
    model_name: str

    async def generate_report(
        self,
        incident: IncidentRecord,
        observations: list[Observation],
        retrieval: RetrievalResult,
    ) -> ProviderResult: ...
