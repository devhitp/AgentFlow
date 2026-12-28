"""Environment-driven application configuration using Pydantic."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Environment = Literal["development", "staging", "production", "test"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
JwtAlgorithm = Literal["HS256", "HS384", "HS512"]

MIN_JWT_SECRET_LENGTH = 32
_ALLOWED_POSTGRES_SCHEMES = ("postgresql+asyncpg://",)
_ALLOWED_TEST_SCHEMES = ("postgresql+asyncpg://", "sqlite+aiosqlite://")
_ALLOWED_HTTP_SCHEMES = ("http", "https")


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="AGENTFLOW_",
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "AgentFlow API"
    app_version: str = "1.0.0"
    environment: Environment = "development"
    debug: bool = False
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: LogLevel = "INFO"
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )

    # Database
    database_url: str = Field(
        description="Async SQLAlchemy database URL (postgresql+asyncpg://...)."
    )
    database_echo: bool = False
    database_pool_size: int = Field(default=5, ge=1, le=100)
    database_max_overflow: int = Field(default=10, ge=0, le=100)
    database_pool_timeout_seconds: float = Field(default=30.0, ge=1.0, le=120.0)
    database_pool_recycle_seconds: int = Field(default=1800, ge=60, le=86400)
    database_connect_timeout_seconds: float = Field(default=10.0, ge=1.0, le=60.0)

    # Observability, Readiness & Admin Authorization (Sprint 9)
    log_format: Literal["console", "json"] | None = None
    event_retention_days: int = Field(default=30, ge=1, le=365)
    worker_stale_after_seconds: float = Field(default=45.0, ge=5.0, le=600.0)
    require_pgvector_for_readiness: bool = False
    admin_emails: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # Evaluation & Benchmarking Limits (Sprint 10)
    eval_max_cases_per_run: int = Field(default=100, ge=1, le=100)
    eval_case_concurrency: int = Field(default=1, ge=1, le=8)
    eval_case_timeout_seconds: float = Field(default=120.0, ge=1.0, le=600.0)
    eval_run_timeout_seconds: float = Field(default=1800.0, ge=10.0, le=7200.0)
    eval_judge_max_retries: int = Field(default=1, ge=0, le=1)
    eval_max_input_bytes: int = Field(default=16384, ge=256, le=65536)
    eval_max_output_bytes: int = Field(default=32768, ge=256, le=262144)

    # Authentication (JWT)
    allow_registration: bool = Field(
        default=False,
        description="Whether public user registration is enabled. "
        "Fail-closed: false by default; must be explicitly enabled.",
    )
    local_registration: bool = Field(
        default=False,
        description=(
            "Opt-in to allow public registration while environment=production. "
            "This is an explicit local-development override, not a production "
            "setting; it is only honored together with allow_registration=true."
        ),
    )
    auth_rate_limit_max_attempts: int = Field(
        default=10,
        ge=1,
        le=1000,
        description="Maximum auth attempts per identifier per window.",
    )
    auth_rate_limit_window_seconds: int = Field(
        default=60,
        ge=1,
        le=86400,
        description="Auth rate-limiting window in seconds.",
    )
    trusted_proxy_ips: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description="Trusted proxy IPs whose X-Forwarded-For is honored.",
    )
    jwt_secret_key: SecretStr = Field(
        description="Secret key used to sign and verify JWT access tokens."
    )
    jwt_algorithm: JwtAlgorithm = "HS256"
    access_token_expire_minutes: int = Field(default=30, ge=1, le=1440)
    jwt_issuer: str = "agentflow-api"
    jwt_audience: str = "agentflow-api"

    # Model Providers (Ollama)
    ollama_base_url: str = Field(
        default="http://127.0.0.1:11434",
        description="Base URL of the local or trusted Ollama service.",
    )
    ollama_connect_timeout_seconds: float = Field(default=5.0, ge=0.5, le=60.0)
    ollama_timeout_seconds: float = Field(default=120.0, ge=1.0, le=600.0)

    # Tool Execution Safety Limits
    tool_max_rounds: int = Field(default=5, ge=1, le=20)
    tool_max_calls_per_execution: int = Field(default=10, ge=1, le=50)
    tool_default_timeout_seconds: float = Field(default=5.0, ge=0.1, le=60.0)
    tool_max_argument_bytes: int = Field(default=8192, ge=256, le=65536)
    tool_max_output_bytes: int = Field(default=8192, ge=256, le=65536)
    tool_max_context_bytes: int = Field(default=32768, ge=1024, le=262144)

    # Workflow Orchestration Limits (LangGraph)
    workflow_max_nodes: int = Field(default=20, ge=2, le=100)
    workflow_max_edges: int = Field(default=40, ge=1, le=200)
    workflow_max_agent_steps: int = Field(default=20, ge=1, le=100)
    workflow_max_duration_seconds: float = Field(default=300.0, ge=1.0, le=1800.0)
    workflow_max_input_bytes: int = Field(default=16384, ge=256, le=131072)
    workflow_max_state_bytes: int = Field(default=65536, ge=1024, le=524288)
    workflow_recursion_limit: int = Field(default=40, ge=5, le=200)

    # Durable Execution Queue & Worker Settings (Sprint 8)
    worker_poll_interval_seconds: float = Field(default=1.0, ge=0.05, le=30.0)
    worker_lease_duration_seconds: float = Field(default=60.0, ge=5.0, le=600.0)
    worker_heartbeat_interval_seconds: float = Field(default=15.0, ge=1.0, le=120.0)
    worker_concurrency: int = Field(default=2, ge=1, le=32)
    worker_max_attempts: int = Field(default=3, ge=1, le=10)
    worker_retry_base_seconds: float = Field(default=2.0, ge=0.1, le=60.0)
    worker_retry_max_seconds: float = Field(default=60.0, ge=1.0, le=600.0)
    checkpoint_retention_days: int = Field(default=30, ge=1, le=365)

    # Embeddings & RAG Configuration
    embedding_provider: Literal["ollama"] = "ollama"
    ollama_embedding_model: str = Field(
        default="nomic-embed-text",
        min_length=1,
        max_length=120,
        description="Ollama embedding model identifier (must be pulled manually).",
    )
    embedding_dimensions: int = Field(default=768, ge=1, le=8192)
    embedding_timeout_seconds: float = Field(default=60.0, ge=1.0, le=300.0)
    embedding_batch_size: int = Field(default=16, ge=1, le=128)

    # Knowledge Ingestion & Retrieval Limits
    knowledge_max_file_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    knowledge_max_extracted_chars: int = Field(default=500_000, ge=1000, le=5_000_000)
    knowledge_chunk_size_chars: int = Field(default=3200, ge=200, le=16000)
    knowledge_chunk_overlap_chars: int = Field(default=480, ge=0, le=4000)
    knowledge_max_chunks_per_document: int = Field(default=500, ge=1, le=5000)
    knowledge_default_top_k: int = Field(default=5, ge=1, le=20)
    knowledge_default_similarity_threshold: float = Field(default=0.25, ge=0.0, le=1.0)
    knowledge_max_context_bytes: int = Field(default=12288, ge=512, le=65536)
    memory_max_context_bytes: int = Field(default=4096, ge=256, le=32768)
    memory_default_top_k: int = Field(default=5, ge=1, le=20)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        """Accept either a JSON array, a comma-separated string, or a list of origins."""
        if value is None or value == "":
            return []
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if raw.startswith("["):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("AGENTFLOW_CORS_ORIGINS JSON value must be a list of strings")
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [origin.strip() for origin in raw.split(",") if origin.strip()]
        raise ValueError("AGENTFLOW_CORS_ORIGINS must be a list or comma-separated string")

    @field_validator("trusted_proxy_ips", mode="before")
    @classmethod
    def parse_trusted_proxy_ips(cls, value: object) -> list[str]:
        """Accept a comma-separated string or list of trusted proxy IPs/CIDRs."""
        if value is None or value == "":
            return []
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        raise ValueError("AGENTFLOW_TRUSTED_PROXY_IPS must be a list or comma-separated string")

    @field_validator("admin_emails", mode="before")
    @classmethod
    def parse_admin_emails(cls, value: object) -> list[str]:
        if value is None or value == "":
            return []
        if isinstance(value, list):
            return [str(item).strip().lower() for item in value if str(item).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if raw.startswith("["):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("AGENTFLOW_ADMIN_EMAILS JSON value must be a list of strings")
                return [str(item).strip().lower() for item in parsed if str(item).strip()]
            return [email.strip().lower() for email in raw.split(",") if email.strip()]
        raise ValueError("AGENTFLOW_ADMIN_EMAILS must be a list or comma-separated string")

    @field_validator("log_format", mode="before")
    @classmethod
    def normalize_log_format(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip().lower()
            return cleaned or None
        return value

    def resolved_log_format(self) -> Literal["console", "json"]:
        if self.log_format is not None:
            return self.log_format
        return "json" if self.environment == "production" else "console"

    @field_validator("environment", mode="before")
    @classmethod
    def normalize_environment(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("jwt_algorithm", mode="before")
    @classmethod
    def normalize_jwt_algorithm(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret_key(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if len(secret.strip()) < MIN_JWT_SECRET_LENGTH:
            raise ValueError(
                f"AGENTFLOW_JWT_SECRET_KEY must be at least {MIN_JWT_SECRET_LENGTH} characters long"
            )
        return value

    @field_validator("ollama_base_url")
    @classmethod
    def validate_ollama_base_url(cls, value: str) -> str:
        raw = value.strip().rstrip("/")
        parsed = urlparse(raw)
        if parsed.scheme not in _ALLOWED_HTTP_SCHEMES or not parsed.hostname:
            raise ValueError("AGENTFLOW_OLLAMA_BASE_URL must be a valid http:// or https:// URL")
        if parsed.username or parsed.password:
            raise ValueError("AGENTFLOW_OLLAMA_BASE_URL must not contain embedded credentials")
        if parsed.query or parsed.fragment:
            raise ValueError(
                "AGENTFLOW_OLLAMA_BASE_URL must not contain query strings or fragments"
            )
        return raw

    @model_validator(mode="after")
    def validate_database_url(self) -> Settings:
        url = self.database_url.strip()
        allowed = _ALLOWED_TEST_SCHEMES if self.environment == "test" else _ALLOWED_POSTGRES_SCHEMES
        if not url.startswith(allowed):
            schemes = ", ".join(allowed)
            raise ValueError(f"AGENTFLOW_DATABASE_URL must start with one of: {schemes}")
        self.database_url = url
        if self.eval_run_timeout_seconds < self.eval_case_timeout_seconds:
            raise ValueError(
                "AGENTFLOW_EVAL_RUN_TIMEOUT_SECONDS must be >= AGENTFLOW_EVAL_CASE_TIMEOUT_SECONDS"
            )
        if self.environment == "production":
            # Explicit local opt-in is permitted only when the operator also sets
            # the dedicated local override; the plain flag alone stays rejected
            # so a production deployment cannot be silently switched to public
            # sign-up by a single variable.
            if self.allow_registration and not self.local_registration:
                raise ValueError(
                    "AGENTFLOW_ALLOW_REGISTRATION must be false in production; "
                    "public registration requires AGENTFLOW_ALLOW_REGISTRATION=true "
                    "together with AGENTFLOW_LOCAL_REGISTRATION=true, or an explicit "
                    "local override."
                )
            if self.debug:
                raise ValueError("AGENTFLOW_DEBUG must be false when environment=production")
            if not self.cors_origins or any(o == "*" for o in self.cors_origins):
                raise ValueError(
                    "AGENTFLOW_CORS_ORIGINS must specify explicit origins (no '*') in production"
                )
            lowered_secret = self.jwt_secret_key.get_secret_value().strip().lower()
            if any(
                marker in lowered_secret
                for marker in ("change-me", "changeme", "replace-me", "dev-secret", "example")
            ):
                raise ValueError(
                    "AGENTFLOW_JWT_SECRET_KEY appears to be a placeholder value in production"
                )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance for the running process."""
    return Settings()
