from agentic_worker.config import Settings
from agentic_worker.llm.base import ReportProvider
from agentic_worker.llm.mock_provider import MockProvider


def build_provider(settings: Settings) -> ReportProvider:
    if settings.provider == "mock":
        return MockProvider()

    from agentic_worker.llm.openai_provider import OpenAIProvider

    if settings.openai_api_key is None:
        raise ValueError("OpenAI provider credentials are unavailable")
    return OpenAIProvider(
        api_key=settings.openai_api_key,
        model=settings.openai_model,
        max_output_tokens=settings.max_provider_output_tokens,
        timeout_seconds=settings.provider_timeout_seconds,
    )
