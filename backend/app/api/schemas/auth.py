import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.api.schemas.schools import ClassOut, SchoolBrief

# Admins are never made through the API (spec 016 AC-1, AC-6).
SignupRole = Literal["teacher", "student"]


class ProfileIn(BaseModel):
    """Role, school and class(es): a student picks exactly one class, a teacher one or more."""

    role: SignupRole
    school_id: uuid.UUID
    class_ids: list[uuid.UUID] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _student_has_one_class(self) -> "ProfileIn":
        if self.role == "student" and len(self.class_ids) != 1:
            raise ValueError("A student belongs to exactly one class.")
        if len(set(self.class_ids)) != len(self.class_ids):
            raise ValueError("A class is listed twice.")
        return self


class SignupIn(ProfileIn):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=120)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str | None
    avatar_url: str | None
    role: str
    status: str
    review_note: str | None
    school_id: uuid.UUID | None
    class_id: uuid.UUID | None


class MeOut(UserOut):
    """The signed-in user with their school and classes spelled out, for the UI."""

    school: SchoolBrief | None = None
    student_class: ClassOut | None = None
    teacher_classes: list[ClassOut] = []


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105  # the OAuth token type, not a secret
    expires_in: int  # seconds
    user: UserOut


class ProvidersOut(BaseModel):
    password: bool = True
    google: bool
