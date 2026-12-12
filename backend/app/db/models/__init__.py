"""ORM models. Import from here so every table is registered on `Base.metadata`."""

from app.db.models.base import EMBEDDING_DIM, Base
from app.db.models.chat import ChatMessage, ChatSession, MessageRole, MessageStatus
from app.db.models.chunk import Chunk
from app.db.models.document import Document, DocumentStatus, ReviewDecision
from app.db.models.embedding_cache import EmbeddingCache
from app.db.models.school import (
    EMIRATES,
    GRADE_LEVELS,
    GradeLevel,
    School,
    SchoolClass,
    TeacherClass,
    UploadBatch,
)
from app.db.models.usage import LlmUsage, UsageKind
from app.db.models.user import User, UserRole, UserStatus

__all__ = [
    "EMBEDDING_DIM",
    "EMIRATES",
    "GRADE_LEVELS",
    "Base",
    "ChatMessage",
    "ChatSession",
    "Chunk",
    "Document",
    "DocumentStatus",
    "EmbeddingCache",
    "GradeLevel",
    "LlmUsage",
    "MessageRole",
    "MessageStatus",
    "ReviewDecision",
    "School",
    "SchoolClass",
    "TeacherClass",
    "UploadBatch",
    "UsageKind",
    "User",
    "UserRole",
    "UserStatus",
]
