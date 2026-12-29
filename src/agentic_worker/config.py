from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="WORKER_", env_file=".env", env_file_encoding="utf-8", extra="forbid"
    )

    environment: Literal["local", "test"] = "local"
    hf_client_id: str | None = Field(default=None, min_length=1)
    enable_byok: bool = False
    workspace_origin: str | None = Field(default=None, pattern=r"^https://[a-z0-9.-]+(:[0-9]+)?$")
    postgres_url: SecretStr | None = None
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    provider: Literal["mock", "openai"] = "mock"
    openai_api_key: SecretStr | None = None
    openai_model: str = Field(default="gpt-4.1-mini", min_length=1, max_length=100)
    max_provider_output_tokens: int = Field(default=2048, ge=128, le=16_384)
    max_request_bytes: int = Field(default=65_536, ge=1_024, le=1_048_576)
    request_read_timeout_seconds: float = Field(default=10.0, gt=0, le=120, allow_inf_nan=False)
    database_path: str = Field(default="agentops.sqlite3", min_length=1, max_length=500)
    max_graph_steps: int = Field(default=8, ge=1, le=32)
    max_tool_calls: int = Field(default=8, ge=1, le=16)
    max_tool_attempts: int = Field(default=2, ge=1, le=3)
    tool_timeout_seconds: float = Field(default=2.0, gt=0, le=30, allow_inf_nan=False)
    provider_timeout_seconds: float = Field(default=5.0, gt=0, le=60, allow_inf_nan=False)
    workflow_timeout_seconds: float = Field(default=30.0, gt=0, le=120, allow_inf_nan=False)
    max_provider_attempts: int = Field(default=2, ge=1, le=3)
    max_tool_output_bytes: int = Field(default=16_384, ge=256, le=65_536)
    max_report_bytes: int = Field(default=65_536, ge=256, le=131_072)
    knowledge_path: str = Field(default="knowledge", min_length=1, max_length=500)
    vector_store_path: str = Field(default="knowledge-index", min_length=1, max_length=500)
    retrieval_top_k: int = Field(default=2, ge=1, le=8)
    retrieval_min_score: float = Field(default=0.12, ge=0, le=1, allow_inf_nan=False)
    retrieval_timeout_seconds: float = Field(default=3.0, gt=0, le=30, allow_inf_nan=False)

    @model_validator(mode="after")
    def provider_configuration(self) -> "Settings":
        if self.enable_byok and not self.hf_client_id:
            raise ValueError("BYOK requires authenticated workspaces")
        if bool(self.hf_client_id) != bool(self.workspace_origin):
            raise ValueError("Set both HF client ID and workspace origin")
        if self.postgres_url is not None and (
            not self.hf_client_id
            or not self.postgres_url.get_secret_value().startswith("postgresql+psycopg://")
        ):
            raise ValueError("PostgreSQL requires workspace login and postgresql+psycopg://")
        if self.hf_client_id and self.provider != "mock":
            raise ValueError("Shared workspaces require the mock provider")
        if self.provider == "openai" and (
            self.openai_api_key is None or not self.openai_api_key.get_secret_value().strip()
        ):
            raise ValueError("OpenAI provider requires WORKER_OPENAI_API_KEY")
        return self
