import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import admin, auth, chat, classes, documents, notifications, schools
from app.config import settings
from app.db.session import engine
from app.ingestion.service import recover_and_reindex
from app.llm.embeddings import get_embedder
from app.notifications import service as notification_service
from app.observability.logging import configure_logging

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    await notification_service.connect()
    embedder = get_embedder()  # fails fast on a missing OPENAI_API_KEY
    # Restarted mid-processing (AC-18) or embedded by another model (ADR 0014): process again.
    queued = await recover_and_reindex(embedder)
    if queued:
        logger.info("resuming document processing", extra={"count": len(queued)})
    yield
    await notification_service.close()
    await engine.dispose()


app = FastAPI(title="AskBuddy", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type"],
)

for router in (
    auth.router,
    documents.router,
    chat.router,
    notifications.router,
    schools.router,
    admin.router,
    classes.router,
):
    app.include_router(router, prefix="/api/v1")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
