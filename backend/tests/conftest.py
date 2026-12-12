"""Shared test settings. Values here apply only when the environment doesn't set them, so
`docker compose exec backend pytest` still uses the compose database."""

import os
import tempfile

os.environ.setdefault("JWT_SECRET", "test-secret-not-for-production-0123456789")
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key-unused")  # the chat model is faked
os.environ.setdefault("CORS_ORIGINS", "http://localhost:5173")
os.environ.setdefault("EMBEDDING_PROVIDER", "fake")
os.environ.setdefault("MODERATION_PROVIDER", "fake")  # content review is faked (spec 016)
# Tests run more than one event loop (pytest-asyncio and starlette TestClient for WebSockets);
# pooled connections belong to one loop, so open a fresh one per checkout.
os.environ.setdefault("DATABASE_POOL", "null")
os.environ.setdefault("UPLOAD_DIR", tempfile.mkdtemp(prefix="hybrid-rag-test-uploads-"))

# Fixtures for integration tests (spec 016); imported after the settings above are in place.
pytest_plugins = ["tests.integration.fixtures16"]
