"""ADR 0013: the Voyage API client, against a fake HTTP transport (no network, no cost)."""

import json
from typing import Any

import httpx
import pytest

from app.config import Settings
from app.db.models.base import EMBEDDING_DIM
from app.llm.embeddings import EmbeddingError, VoyageEmbedder


def _embedder(handler: Any, batch_size: int = 2) -> tuple[VoyageEmbedder, list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []

    def record(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return handler(request)  # type: ignore[no-any-return]  # test handlers return Response

    embedder = VoyageEmbedder("test-key", "voyage-4", batch_size)
    embedder._client = httpx.AsyncClient(transport=httpx.MockTransport(record))
    return embedder, sent


def _ok(request: httpx.Request) -> httpx.Response:
    texts = json.loads(request.content)["input"]
    # Out of order on purpose: the client must sort by "index".
    data = [{"index": i, "embedding": [float(i)] * EMBEDDING_DIM} for i in range(len(texts))]
    return httpx.Response(200, json={"data": data[::-1], "usage": {"total_tokens": 7}})


def test_defaults_are_the_voyage_api_with_voyage_4() -> None:
    assert Settings.model_fields["EMBEDDING_PROVIDER"].default == "voyage"
    assert Settings.model_fields["EMBEDDING_MODEL"].default == "voyage-4"


async def test_request_shape_batching_and_order() -> None:
    embedder, sent = _embedder(_ok)
    result = await embedder.embed(["a", "b", "c"], "query")

    assert [body["input"] for body in sent] == [["a", "b"], ["c"]]  # batches of 2
    assert all(
        body["model"] == "voyage-4"
        and body["input_type"] == "query"
        and body["output_dimension"] == EMBEDDING_DIM == 1024
        for body in sent
    )
    assert [v[0] for v in result.vectors] == [0.0, 1.0, 0.0]  # sorted within each batch
    assert result.tokens == 14


async def test_retries_rate_limits_then_gives_up(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_sleep(_: float) -> None:
        return None

    monkeypatch.setattr("app.llm.embeddings.asyncio.sleep", no_sleep)
    embedder, sent = _embedder(lambda _: httpx.Response(429, json={"detail": "slow down"}))
    with pytest.raises(EmbeddingError):
        await embedder.embed(["a"], "document")
    assert len(sent) == VoyageEmbedder.ATTEMPTS


async def test_client_errors_are_not_retried() -> None:
    embedder, sent = _embedder(lambda _: httpx.Response(401, json={"detail": "bad key"}))
    with pytest.raises(EmbeddingError):
        await embedder.embed(["a"], "document")
    assert len(sent) == 1
