"""Spec 018 T1: the eval reaches the app's own search through `branches()` and `hits_by_ids`."""

import uuid

import httpx

from app.access import search_scope_for
from app.config import settings
from app.db.repositories.search import SearchRepository
from app.db.session import SessionFactory
from app.llm.chat import FakeChatModel
from app.llm.embeddings import FakeEmbedder
from app.llm.moderation import FakeModerator
from app.retrieval.hybrid import HybridRetriever, rrf_fuse
from tests.integration import support
from tests.integration.support import GRADE_9, GRADE_10, auth

Fakes = tuple[FakeEmbedder, FakeChatModel, FakeModerator]


async def test_retrieve_is_the_fusion_of_both_branches(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    embedder, _, _ = fakes
    grade9 = support.DEFAULT[0].classes[GRADE_9]
    teacher = await support.signup(client, emails, prefix="t", role="teacher", grades=(GRADE_9,))
    student = await support.signup(client, emails, prefix="s")
    outsider = await support.signup(client, emails, prefix="o", grades=(GRADE_10,))
    word = f"quorvex{uuid.uuid4().hex[:6]}"
    response = await client.post(
        f"/api/v1/classes/{grade9}/batches",
        data={"name": "Eval T1"},
        files=[
            (
                "files",
                (f"n{i}.md", f"# Part {i}\n\n{word} energy note {i}.\n\nMore text {i}.\n".encode()),
            )
            for i in range(3)
        ],
        headers=auth(teacher),
    )
    assert response.status_code == 201, response.text

    retriever = HybridRetriever(embedder, SessionFactory)
    async with SessionFactory() as session:
        scope = await search_scope_for(session, uuid.UUID(student["id"]))
        other = await search_scope_for(session, uuid.UUID(outsider["id"]))

    found = await retriever.branches(scope, f"{word} energy")
    assert found.bm25, "BM25 found our notes"
    assert found.vector
    result = await retriever.retrieve(scope, f"{word} energy")
    expected = rrf_fuse(found.bm25, found.vector, k=settings.RRF_K, top_n=settings.RETRIEVAL_TOP_N)
    assert [c.hit.chunk_id for c in result.chunks] == [c.hit.chunk_id for c in expected]

    ids = [h.chunk_id for h in reversed(found.bm25)] + [-1]
    async with SessionFactory() as session:
        search = SearchRepository(session)
        hits = await search.hits_by_ids(scope, ids)
        assert [h.chunk_id for h in hits] == ids[:-1]  # order kept, unknown id dropped
        assert {h.content for h in hits} == {h.content for h in found.bm25}
        assert await search.hits_by_ids(other, ids) == []  # never outside the scope
        assert await search.hits_by_ids(scope, []) == []
