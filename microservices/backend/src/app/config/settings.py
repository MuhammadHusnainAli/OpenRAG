"""Single source of non-LLM configuration — pydantic-settings, injected
everywhere. Nothing reads ``os.environ`` ad hoc. All model/provider settings
live separately in ``config/llm.yml`` (see ``app.config.llm_config``).
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import computed_field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_MIN_SECRET_LEN = 32  # RFC 7518 §3.2: HS256 keys must be >= 256 bits


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    #  core 
    app_env: str = "production"
    secret_key: str
    frontend_origin: str = "http://localhost:5000"  # comma-separated, split below

    #  infrastructure
    database_url: str
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672//"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None
    qdrant_collection: str = "documents"
    qdrant_shards: int = 1          # only read when the collection is created

    #  auth / jwt
    access_token_ttl_min: int = 15
    refresh_token_ttl_days: int = 7
    cookie_secure: bool = True
    cookie_domain: str | None = None

    #  oauth 
    google_client_id: str | None = None
    google_client_secret: str | None = None
    microsoft_client_id: str | None = None
    microsoft_client_secret: str | None = None
    microsoft_tenant: str = "common"
    github_client_id: str | None = None
    github_client_secret: str | None = None
    oauth_redirect_base: str = "http://localhost:5000/api/auth"

    #  email policy 
    email_allowlist: str = ""  # comma-separated domains; empty => allow all
    disposable_block: bool = True
    require_email_verification: bool = True

    #  smtp (verification / reset mail) 
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "no-reply@openrag.local"

    #  llm + embeddings
    # All model/provider config lives in config/llm.yml (see app.config.llm_config).

    #  limits
    max_upload_mb: int = 50                 # per-file cap
    max_files_per_session: int = 50         # documents per chat
    max_session_total_mb: int = 1024        # total documents per chat (1 GB)
    # Tokens one person may use within the last 5 hours, 24 hours and 7 days. Written as a
    # number or like 500k, 1M. 0 = no limit. The operator can set others per company.
    usage_limit_5h: int = 1_000_000
    usage_limit_24h: int = 10_000_000
    usage_limit_7d: int = 100_000_000
    max_tool_iterations: int = 8
    max_api_keys_per_user: int = 20
    # Comma-separated LiteLLM model strings agents may select. Empty => any model of
    # the same provider as the default chat model (its key is what gets sent).
    agent_allowed_models: str = ""

    #  chunking (tokens). Small enough to rank precisely; neighbours are added back later.
    chunk_size_tokens: int = 450
    chunk_overlap_tokens: int = 60

    #  retrieval
    # Cross-encoder applied to the hybrid shortlist; empty disables reranking.
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    rerank_candidates: int = 30
    expand_top_hits: int = 4        # hits that also get their neighbouring passages
    ocr_languages: str = "eng"      # Tesseract codes, e.g. "eng+deu"; empty disables OCR
    upload_dir: str = "/data/uploads"

    # Reverse proxies in front of the API that append to X-Forwarded-For.
    # 0 => ignore the header (it is client-controlled when nothing sets it).
    trusted_proxy_count: int = 0

    rate_limit_auth: str = "5/minute"       # credential endpoints (login, register, reset)
    rate_limit_session: str = "60/minute"   # the rest of /api/auth (refresh, logout, oauth)
    rate_limit_search: str = "60/minute"
    rate_limit_chat: str = "20/minute"
    rate_limit_upload: str = "30/hour"
    rate_limit_mcp: str = "120/minute"
    rate_limit_library: str = "1200/minute"  # library uploads come in bulk

    # library documents handed to the bulk workers at a time; the rest wait in Postgres
    bulk_max_in_flight: int = 200
    # LiteLLM model that checks answers against their sources; empty = the chat model
    guardrail_model: str = ""

    @field_validator("qdrant_api_key", "cookie_domain", "smtp_host", "smtp_user", mode="before")
    @classmethod
    def _blank_is_none(cls, value):
        """docker-compose passes unset variables through as empty strings."""
        return value or None

    @field_validator("usage_limit_5h", "usage_limit_24h", "usage_limit_7d", mode="before")
    @classmethod
    def _short_number(cls, value):
        if isinstance(value, str):
            value = value.strip()
            if unit := {"k": 10**3, "m": 10**6}.get(value[-1:].lower()):
                value = round(float(value[:-1]) * unit)
        if int(value) < 0:
            raise ValueError("must be 0 (no limit) or more")
        return value

    @model_validator(mode="after")
    def _check(self):
        if self.is_production and len(self.secret_key) < _MIN_SECRET_LEN:
            raise ValueError(f"SECRET_KEY must be at least {_MIN_SECRET_LEN} characters")
        if not 0 <= self.chunk_overlap_tokens < self.chunk_size_tokens:
            raise ValueError("CHUNK_OVERLAP_TOKENS must be smaller than CHUNK_SIZE_TOKENS")
        return self

    #  derived 
    @computed_field
    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.frontend_origin.split(",") if o.strip()]

    @property
    def allowlist_domains(self) -> set[str]:
        return {d.strip().lower() for d in self.email_allowlist.split(",") if d.strip()}

    @property
    def allowed_agent_models(self) -> set[str]:
        return {m.strip() for m in self.agent_allowed_models.split(",") if m.strip()}

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def max_session_total_bytes(self) -> int:
        return self.max_session_total_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
