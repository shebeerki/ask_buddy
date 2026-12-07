"""Embedding providers behind one Protocol (constitution rule 7)."""

import asyncio
import hashlib
import logging
import math
import struct
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Literal, Protocol

import httpx

from app.config import settings
from app.db.models import EMBEDDING_DIM

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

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


class VoyageEmbedder:
    """Voyage AI embeddings over HTTP, with batching, backoff on errors and rate limits (AC-16)."""

    provider = "voyage"
    URL = "https://api.voyageai.com/v1/embeddings"
    ATTEMPTS = 3  # for timeouts and 5xx
    RATE_LIMIT_BACKOFF_S = 10.0  # 10 s, 20 s, 40 s… unless Voyage sends Retry-After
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
            "input_type": input_type,
            "output_dimension": self.dim,
        }
        waited = 0.0
        attempt = 0
        while True:
            attempt += 1
            delay: float | None
            try:
                response = await self._client.post(self.URL, json=body)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                error = f"Voyage unreachable: {type(exc).__name__}"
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
                    # Rate limits are per minute: wait as long as Voyage asks, within a budget
                    # (long for uploads in the background, short for a user's question).
                    error = f"Voyage rate limit reached (429): {detail}"
                    delay = _retry_after(response) or self.RATE_LIMIT_BACKOFF_S * 2 ** (attempt - 1)
                    if waited + delay > self.RATE_LIMIT_BUDGET_S[input_type]:
                        delay = None
                elif status >= 500:
                    error = f"Voyage error ({status}): {detail}"
                    delay = self._backoff(attempt)
                else:  # 4xx: a bad key, model or request; retrying can't help
                    error = f"Voyage rejected the request ({status}): {detail}"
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
    """Voyage's own explanation, shortened. Never contains the API key."""
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    text = str(detail) if detail else response.text
    return " ".join(text.split())[:200] or "no details"


def _retry_after(response: httpx.Response) -> float | None:
    """Seconds from a numeric Retry-After header, capped at a minute."""
    try:
        return min(60.0, max(0.0, float(response.headers["retry-after"])))
    except (KeyError, ValueError):
        return None


class LocalEmbedder:
    """An open-weight model run in-process on CPU (ADR 0005): voyage-4-nano by default.

    - The model's code comes from its Hugging Face repo (`trust_remote_code`), so the
      revision is pinned: a new upload can't change what runs here.
    - float32: on CPU it measured ~4x faster than the model's default bfloat16.
    - Vectors are truncated to `dim` (Matryoshka) and re-normalised to unit length.
    - Encoding runs in a worker thread, in small batches, so a question asked during an
      upload waits for at most one small batch.
    """

    provider = "local"

    def __init__(
        self,
        repo_id: str,
        revision: str,
        batch_size: int = 8,
        dim: int = EMBEDDING_DIM,
        max_tokens: int = 1024,
    ):
        self.repo_id = repo_id
        self.revision = revision
        self.model = repo_id.rsplit("/", 1)[-1]  # stored in chunks.embedding_model and cache keys
        self.dim = dim
        self._batch_size = batch_size
        self._max_tokens = max_tokens
        self._st: SentenceTransformer | None = None
        self._load_lock = threading.Lock()

    def load(self) -> "SentenceTransformer":
        """Load once (downloads ~700 MB on first use). Safe to call from several threads."""
        with self._load_lock:
            if self._st is None:
                import torch
                from sentence_transformers import SentenceTransformer

                started = time.perf_counter()
                self._st = SentenceTransformer(
                    self.repo_id,
                    revision=self.revision,
                    trust_remote_code=True,
                    device="cpu",
                    truncate_dim=self.dim,
                    model_kwargs={"dtype": torch.float32},
                )
                # The model accepts 32k tokens; cap it so one huge chunk can't exhaust RAM.
                self._st.max_seq_length = min(
                    self._st.max_seq_length or self._max_tokens, self._max_tokens
                )
                logger.info(
                    "embedding model loaded",
                    extra={
                        "model": self.repo_id,
                        "revision": self.revision,
                        "duration_ms": int((time.perf_counter() - started) * 1000),
                    },
                )
            return self._st

    async def embed(self, texts: list[str], input_type: InputType) -> EmbeddingResult:
        vectors: list[list[float]] = []
        tokens = 0
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            try:
                result = await asyncio.to_thread(self._embed_sync, batch, input_type)
            except Exception as exc:
                raise EmbeddingError(f"Local embedding failed: {exc}") from exc
            vectors.extend(result.vectors)
            tokens += result.tokens
        return EmbeddingResult(vectors, tokens)

    def _embed_sync(self, texts: list[str], input_type: InputType) -> EmbeddingResult:
        import numpy as np

        st = self.load()
        encode = st.encode_query if input_type == "query" else st.encode_document
        raw = encode(texts, batch_size=len(texts), convert_to_numpy=True, show_progress_bar=False)
        norms = np.linalg.norm(raw, axis=1, keepdims=True)
        unit = raw / np.where(norms == 0, 1.0, norms)
        tokens = sum(len(ids) for ids in st.tokenizer(texts)["input_ids"])
        return EmbeddingResult(unit.astype(float).tolist(), tokens)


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
        if settings.EMBEDDING_PROVIDER == "local":
            _embedder = LocalEmbedder(
                settings.LOCAL_EMBEDDING_MODEL,
                settings.LOCAL_EMBEDDING_REVISION,
                settings.LOCAL_EMBEDDING_BATCH_SIZE,
                max_tokens=settings.LOCAL_EMBEDDING_MAX_TOKENS,
            )
        elif settings.EMBEDDING_PROVIDER == "voyage":
            if settings.VOYAGE_API_KEY is None:
                raise RuntimeError("EMBEDDING_PROVIDER=voyage needs VOYAGE_API_KEY")
            _embedder = VoyageEmbedder(
                settings.VOYAGE_API_KEY.get_secret_value(),
                settings.EMBEDDING_MODEL,
                settings.EMBEDDING_BATCH_SIZE,
            )
        else:
            _embedder = FakeEmbedder()
    return _embedder
