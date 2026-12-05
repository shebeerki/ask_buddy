"""Async engine and session factory. One session per request (see app/dependencies.py);
background work and streaming responses open their own with `SessionFactory()`."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings

engine = (
    create_async_engine(str(settings.DATABASE_URL), poolclass=NullPool)
    if settings.DATABASE_POOL == "null"
    else create_async_engine(str(settings.DATABASE_URL), pool_pre_ping=True)
)
SessionFactory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
