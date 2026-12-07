"""ADR 0014: the OpenAI embeddings client, against a fake HTTP transport (no network, no cost)."""

import json
from typing import Any

import httpx
import pytest

from app.config import Settings
from app.db.models.base import EMBEDDING_DIM
from app.llm.embeddings import EmbeddingError, OpenAIEmbedder


def _embedder(handler: Any, batch_size: int = 2) -> tuple[OpenAIEmbedder, list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []

    def record(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return handler(request)  # type: ignore[no-any-return]  # test handlers return Response

    embedder = OpenAIEmbedder("test-key", "text-embedding-3-small", batch_size)
    embedder._client = httpx.AsyncClient(transport=httpx.MockTransport(record))
    return embedder, sent


def _ok(request: httpx.Request) -> httpx.Response:
    texts = json.loads(request.content)["input"]
    # Out of order on purpose: the client must sort by "index".
    data = [{"index": i, "embedding": [float(i)] * EMBEDDING_DIM} for i in range(len(texts))]
    return httpx.Response(
        200, json={"data": data[::-1], "usage": {"prompt_tokens": 7, "total_tokens": 7}}
    )


def test_defaults_are_openai_text_embedding_3_small() -> None:
    assert Settings.model_fields["EMBEDDING_PROVIDER"].default == "openai"
    assert Settings.model_fields["EMBEDDING_MODEL"].default == "text-embedding-3-small"


async def test_request_shape_batching_and_order() -> None:
    embedder, sent = _embedder(_ok)
    result = await embedder.embed(["a", "b", "c"], "query")

    assert [body["input"] for body in sent] == [["a", "b"], ["c"]]  # batches of 2
    assert all(
        body["model"] == "text-embedding-3-small"
        and body["dimensions"] == EMBEDDING_DIM == 1024  # shortened to the schema's size
        and body["encoding_format"] == "float"
        and "input_type" not in body  # OpenAI has no query/document distinction
        for body in sent
    )
    assert [v[0] for v in result.vectors] == [0.0, 1.0, 0.0]  # sorted within each batch
    assert result.tokens == 14


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waited: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waited.append(seconds)

    monkeypatch.setattr("app.llm.embeddings.asyncio.sleep", fake_sleep)
    return waited


def _limited(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        429, json={"error": {"message": "Rate limit reached for requests", "type": "requests"}}
    )


async def test_rate_limited_uploads_back_off_within_a_minute(sleeps: list[float]) -> None:
    embedder, sent = _embedder(_limited)
    with pytest.raises(
        EmbeddingError, match=r"OpenAI rate limit reached \(429\): Rate limit reached for requests"
    ):
        await embedder.embed(["a"], "document")
    assert sleeps == [10, 20]  # the next wait (40 s) would pass the 60 s budget
    assert len(sent) == 3


async def test_rate_limited_questions_fail_fast(sleeps: list[float]) -> None:
    embedder, sent = _embedder(_limited)
    with pytest.raises(EmbeddingError, match="429"):
        await embedder.embed(["what is a refund?"], "query")
    assert sleeps == []
    assert len(sent) == 1


async def test_retry_after_is_honoured(sleeps: list[float]) -> None:
    answers = iter(
        [httpx.Response(429, headers={"Retry-After": "2"}, json={"error": {"message": "wait"}})]
    )
    embedder, sent = _embedder(lambda request: next(answers, None) or _ok(request))
    result = await embedder.embed(["a"], "query")
    assert sleeps == [2.0]
    assert len(sent) == 2
    assert len(result.vectors) == 1


async def test_server_errors_retry_twice(sleeps: list[float]) -> None:
    embedder, sent = _embedder(lambda _: httpx.Response(503, text="upstream down"))
    with pytest.raises(EmbeddingError, match=r"OpenAI error \(503\): upstream down"):
        await embedder.embed(["a"], "document")
    assert sleeps == [1, 2]
    assert len(sent) == OpenAIEmbedder.ATTEMPTS


async def test_client_errors_are_not_retried(sleeps: list[float]) -> None:
    embedder, sent = _embedder(
        lambda _: httpx.Response(401, json={"error": {"message": "Incorrect API key provided"}})
    )
    with pytest.raises(EmbeddingError, match=r"rejected the request \(401\): Incorrect API key"):
        await embedder.embed(["a"], "document")
    assert len(sent) == 1
    assert sleeps == []
