import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth, chat, documents, notifications
from app.config import settings
from app.db.repositories.documents import DocumentRepository
from app.db.session import SessionFactory, engine
from app.ingestion.service import IngestionService
from app.llm.embeddings import LocalEmbedder, get_embedder
from app.notifications import service as notification_service
from app.observability.logging import configure_logging

configure_logging()
logger = logging.getLogger(__name__)
_background: set["asyncio.Task[object]"] = set()  # keeps startup tasks referenced


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    await notification_service.connect()
    embedder = get_embedder()
    if isinstance(embedder, LocalEmbedder):
        # Load the model in the background: the API is up at once, and the first upload or
        # question doesn't pay the load time (or the ~700 MB download on first start).
        warm_up = asyncio.create_task(asyncio.to_thread(embedder.load))
        _background.add(warm_up)
        warm_up.add_done_callback(_background.discard)
        warm_up.add_done_callback(_log_warm_up_failure)
    # AC-18: documents left mid-processing by a restart are processed again.
    async with SessionFactory() as session, session.begin():
        pending = await DocumentRepository(session).reset_processing_to_pending()
    if pending:
        logger.info("resuming document processing", extra={"count": len(pending)})
        service = IngestionService(embedder)
        for document_id in pending:
            service.schedule(document_id)
    yield
    await notification_service.close()
    await engine.dispose()


def _log_warm_up_failure(task: "asyncio.Task[object]") -> None:
    if not task.cancelled() and task.exception() is not None:
        logger.error("embedding model failed to load", exc_info=task.exception())


app = FastAPI(title="AskBuddy", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type"],
)

for router in (auth.router, documents.router, chat.router, notifications.router):
    app.include_router(router, prefix="/api/v1")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
