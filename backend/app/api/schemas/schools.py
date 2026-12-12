import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.models import EMIRATES, SchoolClass


class GradeLevelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str


class SchoolBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    emirate: str


class ClassOut(BaseModel):
    """One grade at one school."""

    id: uuid.UUID
    school_id: uuid.UUID
    school_name: str | None
    grade_level_id: int
    grade_name: str

    @classmethod
    def of(cls, school_class: SchoolClass, school_name: str | None = None) -> "ClassOut":
        return cls(
            id=school_class.id,
            school_id=school_class.school_id,
            school_name=school_name,
            grade_level_id=school_class.grade_level_id,
            grade_name=school_class.grade_level.name,
        )


class SchoolOut(SchoolBrief):
    curriculum: str | None
    classes: list[ClassOut]
    created_at: datetime


class SchoolIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    emirate: str
    curriculum: str | None = Field(default=None, max_length=80)
    grade_level_ids: list[int] = Field(min_length=1, max_length=20)

    @field_validator("name")
    @classmethod
    def _strip(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("emirate")
    @classmethod
    def _emirate(cls, value: str) -> str:
        if value not in EMIRATES:
            raise ValueError(f"Emirate must be one of: {', '.join(EMIRATES)}.")
        return value


class SchoolUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    emirate: str | None = None
    curriculum: str | None = Field(default=None, max_length=80)
    grade_level_ids: list[int] | None = Field(default=None, min_length=1, max_length=20)

    @field_validator("name")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return " ".join(value.split()) if value else value

    @field_validator("emirate")
    @classmethod
    def _emirate(cls, value: str | None) -> str | None:
        if value is not None and value not in EMIRATES:
            raise ValueError(f"Emirate must be one of: {', '.join(EMIRATES)}.")
        return value
