"""Embedding providers behind one Protocol (constitution rule 7)."""

import asyncio
import hashlib
import logging
import math
import struct
from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal, Protocol

import httpx

from app.config import settings
from app.db.models import EMBEDDING_DIM

logger = logging.getLogger(__name__)

InputType = Literal["document", "query"]


@dataclass(frozen=True)
class EmbeddingResult:
    vectors: list[list[float]]
    tokens: int  # as reported by the provider, for llm_usage


class EmbeddingError(Exception):
    """The provider failed after all retries (AC-16)."""


class Embedder(Protocol):
    provider: str
    model: str
    dim: int

    async def embed(self, texts: list[str], input_type: InputType) -> EmbeddingResult: ...


class OpenAIEmbedder:
    """OpenAI embeddings over HTTPS (ADR 0014): batching, backoff on errors and rate limits.

    `dimensions` shortens text-embedding-3 vectors to the schema's 1024. The model has no
    query/document distinction; `input_type` only picks the rate-limit budget.
    """

    provider = "openai"
    URL = "https://api.openai.com/v1/embeddings"
    ATTEMPTS = 3  # for timeouts and 5xx
    RATE_LIMIT_BACKOFF_S = 10.0  # 10 s, 20 s, 40 s… unless the API sends Retry-After
    # Longest total wait for rate limits: uploads are processed in the background and can
    # wait out a per-minute limit; a question must fail fast instead of hanging the chat.
    RATE_LIMIT_BUDGET_S: ClassVar[Mapping[str, float]] = {"document": 60.0, "query": 3.0}

    def __init__(self, api_key: str, model: str, batch_size: int, dim: int = EMBEDDING_DIM):
        self.model = model
        self.dim = dim
        self._batch_size = batch_size
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=5.0),
            headers={"Authorization": f"Bearer {api_key}"},
        )

    async def embed(self, texts: list[str], input_type: InputType) -> EmbeddingResult:
        vectors: list[list[float]] = []
        tokens = 0
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            result = await self._embed_batch(batch, input_type)
            vectors.extend(result.vectors)
            tokens += result.tokens
        return EmbeddingResult(vectors, tokens)

    async def _embed_batch(self, texts: list[str], input_type: InputType) -> EmbeddingResult:
        body = {
            "input": texts,
            "model": self.model,
            "dimensions": self.dim,
            "encoding_format": "float",
        }
        waited = 0.0
        attempt = 0
        while True:
            attempt += 1
            delay: float | None
            try:
                response = await self._client.post(self.URL, json=body)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                error = f"OpenAI unreachable: {type(exc).__name__}"
                delay = self._backoff(attempt)
            else:
                if response.is_success:
                    payload = response.json()
                    data = sorted(payload["data"], key=lambda d: d["index"])
                    return EmbeddingResult(
                        [d["embedding"] for d in data], int(payload["usage"]["total_tokens"])
                    )
                status = response.status_code
                detail = _error_detail(response)
                if status == 429:
                    error = f"OpenAI rate limit reached (429): {detail}"
                    delay = _retry_after(response) or self.RATE_LIMIT_BACKOFF_S * 2 ** (attempt - 1)
                    if waited + delay > self.RATE_LIMIT_BUDGET_S[input_type]:
                        delay = None
                elif status >= 500:
                    error = f"OpenAI error ({status}): {detail}"
                    delay = self._backoff(attempt)
                else:  # 4xx: a bad key, model or request; retrying can't help
                    error = f"OpenAI rejected the request ({status}): {detail}"
                    delay = None
            if delay is None:
                raise EmbeddingError(error)
            logger.warning(
                "embedding retry", extra={"attempt": attempt, "delay_s": delay, "error": error}
            )
            await asyncio.sleep(delay)
            waited += delay

    def _backoff(self, attempt: int) -> float | None:
        """Transient failures: 1 s, 2 s, then give up."""
        return float(2 ** (attempt - 1)) if attempt < self.ATTEMPTS else None


def _error_detail(response: httpx.Response) -> str:
    """The API's own explanation ({"error": {"message": ...}}), shortened. Never the key."""
    try:
        payload = response.json()
    except ValueError:
        payload = None
    detail = None
    if isinstance(payload, dict):
        error = payload.get("error")
        detail = error.get("message") if isinstance(error, dict) else error or payload.get("detail")
    text = str(detail) if detail else response.text
    return " ".join(text.split())[:200] or "no details"


def _retry_after(response: httpx.Response) -> float | None:
    """Seconds from a numeric Retry-After header, capped at a minute."""
    try:
        return min(60.0, max(0.0, float(response.headers["retry-after"])))
    except (KeyError, ValueError):
        return None


class FakeEmbedder:
    """Deterministic vectors from a hash of the text. For tests and running without a key:
    BM25 still works, but vector search results are meaningless."""

    provider = "fake"

    def __init__(self, model: str = "fake-hash", dim: int = EMBEDDING_DIM):
        self.model = model
        self.dim = dim
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str], input_type: InputType) -> EmbeddingResult:
        self.calls.append(list(texts))
        return EmbeddingResult([self.vector(t) for t in texts], sum(len(t.split()) for t in texts))

    def vector(self, text: str) -> list[float]:
        values: list[float] = []
        counter = 0
        while len(values) < self.dim:
            digest = hashlib.sha256(f"{counter}:{text}".encode()).digest()
            values.extend(v / 2**31 for v in struct.unpack("<8i", digest))
            counter += 1
        values = values[: self.dim]
        norm = math.sqrt(sum(v * v for v in values)) or 1.0
        return [v / norm for v in values]


_embedder: Embedder | None = None


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        if settings.EMBEDDING_PROVIDER == "openai":
            if settings.OPENAI_API_KEY is None:
                raise RuntimeError("EMBEDDING_PROVIDER=openai needs OPENAI_API_KEY")
            _embedder = OpenAIEmbedder(
                settings.OPENAI_API_KEY.get_secret_value(),
                settings.EMBEDDING_MODEL,
                settings.EMBEDDING_BATCH_SIZE,
            )
        else:
            _embedder = FakeEmbedder()
    return _embedder
