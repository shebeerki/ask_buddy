from pathlib import Path
from typing import Literal

from pydantic import PostgresDsn, SecretStr, computed_field, field_validator, model_validator
from pydantic_core import MultiHostUrl
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    """Every setting comes from the environment or backend/.env. Secrets are SecretStr so they
    never appear in reprs or logs (constitution rule 10)."""

    model_config = SettingsConfigDict(env_file=ENV_PATH, env_ignore_empty=True, extra="ignore")

    # --- Database
    POSTGRES_USER: str
    POSTGRES_PASSWORD: SecretStr
    POSTGRES_DB: str
    POSTGRES_HOST: str
    POSTGRES_PORT: int

    # --- HTTP
    CORS_ORIGINS: str  # comma-separated
    FRONTEND_URL: str = "http://localhost:5173"  # where OAuth sends the browser back to

    # --- Auth (spec 003)
    JWT_SECRET: SecretStr  # e.g. `openssl rand -hex 32`
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24
    GOOGLE_CLIENT_ID: str | None = None  # Google sign-in is offered only when both are set
    GOOGLE_CLIENT_SECRET: SecretStr | None = None
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/auth/google/callback"

    # --- Notifications (spec 004, ADR 0006): live over WebSocket, kept in Redis for users
    # who are offline. Each user's stream keeps at most NOTIFICATION_MAX_PER_USER events and
    # expires NOTIFICATION_RETENTION_DAYS after the last one.
    REDIS_URL: str = "redis://localhost:6379/0"
    NOTIFICATION_RETENTION_DAYS: int = 7
    NOTIFICATION_MAX_PER_USER: int = 500
    # "null" opens a fresh DB connection per checkout (tests that run several event loops).
    DATABASE_POOL: Literal["queue", "null"] = "queue"

    # --- Uploads (spec 002)
    UPLOAD_DIR: Path = Path("/data/uploads")
    MAX_UPLOAD_MB: int = 20
    ALLOWED_EXTENSIONS: str = ".pdf,.md,.txt"

    # --- Embeddings (spec 002, ADR 0005). The dimension is fixed by the vector(1024) columns.
    # local: open-weight model in the backend process (no key, CPU); voyage: hosted API;
    # fake: hash vectors for tests (vector search is meaningless).
    # voyage = Voyage AI API (ADR 0013); local = voyage-4-nano in-process (ADR 0005); fake = tests
    EMBEDDING_PROVIDER: Literal["local", "voyage", "fake"] = "voyage"
    LOCAL_EMBEDDING_MODEL: str = "voyageai/voyage-4-nano"
    # Pinned because the model runs code from its repo (trust_remote_code). Change on purpose.
    LOCAL_EMBEDDING_REVISION: str = "587d8d6dcaec029a9779c2098d6af020e4a07c01"
    LOCAL_EMBEDDING_BATCH_SIZE: int = 8  # small, so questions don't wait behind uploads
    # Longest input embedded (tokens). Chunks target ~400; attention memory grows with the
    # square of the length, so this bounds RAM. Longer chunks keep their full text for BM25.
    LOCAL_EMBEDDING_MAX_TOKENS: int = 1024
    # Hosted model when EMBEDDING_PROVIDER=voyage. Any voyage-4 model (large, 4, lite) is
    # compatible with vectors already stored by another 4-series model, nano included.
    EMBEDDING_MODEL: str = "voyage-4"
    EMBEDDING_BATCH_SIZE: int = 64
    VOYAGE_API_KEY: SecretStr | None = None

    # --- Chat (spec 003)
    ANTHROPIC_API_KEY: SecretStr
    ANTHROPIC_MODEL: str = "claude-opus-5-5"
    # Thinking can't be disabled on Claude Opus 5.5; `low` effort keeps time to first token
    # short for chat. Raise it if answers need more reasoning.
    ANTHROPIC_EFFORT: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    ANTHROPIC_MAX_TOKENS: int = 8000
    ANTHROPIC_FALLBACKS: bool = True  # server-side refusal fallback (Claude API only)
    # Earlier messages sent with each question (spec 007). The window grows to MAX, then the
    # oldest are dropped in steps of MAX - KEEP, so the prompt's start (and Claude's prompt
    # cache) stays the same for many questions in a row.
    CHAT_HISTORY_MAX_MESSAGES: int = 40
    CHAT_HISTORY_KEEP_MESSAGES: int = 20
    PROMPT_CACHE_ENABLED: bool = True  # cache_control on the last earlier message (ADR 0011)
    RETRIEVAL_CANDIDATES: int = 50  # top k from each of BM25 and vector search
    RETRIEVAL_TOP_N: int = 8  # chunks given to the model after RRF
    RRF_K: int = 60

    @model_validator(mode="after")
    def _history_window(self) -> "Settings":
        keep, most = self.CHAT_HISTORY_KEEP_MESSAGES, self.CHAT_HISTORY_MAX_MESSAGES
        if not 0 < keep < most:
            raise ValueError("Need 0 < CHAT_HISTORY_KEEP_MESSAGES < CHAT_HISTORY_MAX_MESSAGES")
        if (most - keep) % 2:
            raise ValueError(
                "CHAT_HISTORY_MAX_MESSAGES - CHAT_HISTORY_KEEP_MESSAGES must be even, "
                "so a trimmed history starts with a question"
            )
        return self

    @field_validator("JWT_SECRET")
    @classmethod
    def _long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().encode()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 bytes (e.g. `openssl rand -hex 32`)")
        return value

    @computed_field  # type: ignore[prop-decorator]  # pydantic's documented pattern
    @property
    def DATABASE_URL(self) -> PostgresDsn:  # noqa: N802  # matches the env-style names
        return MultiHostUrl.build(  # type: ignore[return-value]  # PostgresDsn is a MultiHostUrl
            scheme="postgresql+psycopg",
            username=self.POSTGRES_USER,
            password=self.POSTGRES_PASSWORD.get_secret_value(),
            host=self.POSTGRES_HOST,
            port=self.POSTGRES_PORT,
            path=self.POSTGRES_DB,
        )

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def allowed_extensions(self) -> set[str]:
        return {e.strip().lower() for e in self.ALLOWED_EXTENSIONS.split(",") if e.strip()}

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_MB * 1024 * 1024

    @property
    def google_enabled(self) -> bool:
        return bool(self.GOOGLE_CLIENT_ID and self.GOOGLE_CLIENT_SECRET)


settings = Settings()  # values come from the environment
