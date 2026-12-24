from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_worker.config import Settings
from agentic_worker.llm.factory import build_provider


def test_environment_overrides_dotenv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("WORKER_LOG_LEVEL=WARNING\n", encoding="utf-8")
    monkeypatch.setenv("WORKER_LOG_LEVEL", "ERROR")
    assert Settings(_env_file=dotenv).log_level == "ERROR"
    monkeypatch.delenv("WORKER_LOG_LEVEL")
    assert Settings(_env_file=dotenv).log_level == "WARNING"


@pytest.mark.parametrize("value", ["0", "-1", "1048577", "not-a-number"])
def test_invalid_limits(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORKER_MAX_REQUEST_BYTES", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("value", ["0", "-1", "121", "nan", "inf", "not-a-number"])
def test_invalid_request_read_timeout(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORKER_REQUEST_READ_TIMEOUT_SECONDS", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_request_read_timeout_accepts_configured_upper_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WORKER_REQUEST_READ_TIMEOUT_SECONDS", "120")
    assert Settings(_env_file=None).request_read_timeout_seconds == 120


def test_unknown_settings_rejected(tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("WORKER_LOG_LEVLE=DEBUG\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        Settings(_env_file=dotenv)


def test_unsupported_environment_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORKER_ENVIRONMENT", "production")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_mock_provider_is_the_offline_default() -> None:
    settings = Settings(_env_file=None)
    provider = build_provider(settings)
    assert provider.provider_name == "deterministic_mock"
    assert settings.openai_api_key is None


def test_openai_provider_requires_a_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORKER_PROVIDER", "openai")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_openai_secret_is_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORKER_PROVIDER", "openai")
    monkeypatch.setenv("WORKER_OPENAI_API_KEY", "phase-4-secret")
    settings = Settings(_env_file=None)
    provider = build_provider(settings)
    assert provider.provider_name == "openai"
    assert provider.model_name == "gpt-4.1-mini"
    assert "phase-4-secret" not in repr(settings)
