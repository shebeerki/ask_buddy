"""LocalEmbedder logic with a stand-in model, so tests never download the real one."""

from typing import Any

import numpy as np
import pytest

from app.llm.embeddings import EmbeddingError, LocalEmbedder


class StandInModel:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str]]] = []
        self.tokenizer = lambda texts: {"input_ids": [t.split() for t in texts]}

    def _vectors(self, texts: list[str]) -> Any:
        # Deliberately not unit length, like Matryoshka-truncated output.
        return np.array([[float(len(t)), 3.0] + [0.0] * 1022 for t in texts])

    def encode_query(self, texts: list[str], **_: Any) -> Any:
        self.calls.append(("query", texts))
        return self._vectors(texts)

    def encode_document(self, texts: list[str], **_: Any) -> Any:
        self.calls.append(("document", texts))
        return self._vectors(texts)


def _embedder(batch_size: int = 2) -> tuple[LocalEmbedder, StandInModel]:
    embedder = LocalEmbedder("voyageai/voyage-4-nano", "rev", batch_size=batch_size)
    model = StandInModel()
    embedder._st = model  # type: ignore[assignment]  # stand-in for SentenceTransformer
    return embedder, model


def test_model_name_is_the_repo_name() -> None:
    assert LocalEmbedder("voyageai/voyage-4-nano", "rev").model == "voyage-4-nano"


async def test_documents_and_queries_use_their_own_prompts_in_small_batches() -> None:
    embedder, model = _embedder(batch_size=2)
    result = await embedder.embed(["a b", "c", "d e f", "g h", "i"], "document")
    assert [kind for kind, _ in model.calls] == ["document"] * 3  # batches of 2, 2, 1
    assert [len(texts) for _, texts in model.calls] == [2, 2, 1]
    assert len(result.vectors) == 5
    assert result.tokens == 9  # words in the stand-in tokenizer

    await embedder.embed(["what?"], "query")
    assert model.calls[-1] == ("query", ["what?"])


async def test_vectors_are_unit_length() -> None:
    embedder, _ = _embedder()
    result = await embedder.embed(["hello world"], "query")
    assert len(result.vectors[0]) == 1024
    assert sum(v * v for v in result.vectors[0]) == pytest.approx(1.0)


async def test_model_errors_become_embedding_errors() -> None:
    embedder, model = _embedder()

    def boom(*_: Any, **__: Any) -> Any:
        raise RuntimeError("out of memory")

    model.encode_document = boom  # type: ignore[method-assign]
    with pytest.raises(EmbeddingError):
        await embedder.embed(["x"], "document")
