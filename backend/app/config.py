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
    ALLOWED_EXTENSIONS: str = ".pdf,.md,.txt,.docx"
    MAX_BATCH_FILES: int = 50  # files in one bulk upload of class materials (spec 016)

    # --- Content review of uploads (spec 016, ADR 0021). Flagged files are held for an admin.
    # claude: Claude with structured output; fake: flags text containing FAKE_FLAG_MARKER (tests);
    # off: no review (every file counts as clean). Unset falls back to "claude".
    MODERATION_PROVIDER: Literal["claude", "fake", "off"] = "claude"
    MODERATION_MODEL: str = "claude-opus-5-5"
    MODERATION_EFFORT: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    MODERATION_WINDOW_CHARS: int = 24_000  # text per review call
    MODERATION_MAX_WINDOWS: int = 20  # calls per file at most, spread over the whole file
    MODERATION_TIMEOUT_S: float = 60.0

    # --- Embeddings (spec 002, ADR 0014). The dimension is fixed by the vector(1024) columns;
    # text-embedding-3 models are shortened to it by the API. Changing the model re-indexes
    # documents at the next start (ingestion.service.recover_and_reindex).
    # openai: OpenAI embeddings API; fake: hash vectors for tests (vector search is meaningless)
    EMBEDDING_PROVIDER: Literal["openai", "fake"] = "openai"
    EMBEDDING_MODEL: str = "text-embedding-3-small"
    EMBEDDING_BATCH_SIZE: int = 64  # texts per request (the API allows up to 2,048)
    OPENAI_API_KEY: SecretStr | None = None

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
    # Input guardrails (spec 010)
    CHAT_MAX_QUESTION_CHARS: int = 4000
    CHAT_RATE_LIMIT_PER_MINUTE: int = 10
    CHAT_RATE_LIMIT_PER_DAY: int = 300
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
