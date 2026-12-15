"""Admin tasks outside the API (spec 016 AC-6).

    uv run python -m app.cli create-admin --email admin@school.ae --name "Site Admin"
    uv run python -m app.cli create-school --name "Al Noor School" --emirate Dubai \
        --grades "Grade 9" "Grade 10"
    uv run python -m app.cli create-teacher --email t@school.ae --name "Ms Sara" \
        --school "Al Noor School" --grades "Grade 9" "Grade 10"
    uv run python -m app.cli create-student --email s@school.ae --name "Omar" \
        --school "Al Noor School" --grade "Grade 9"
    uv run python -m app.cli approve-all [--role teacher|student]

create-admin asks for the password (or reads ADMIN_PASSWORD). An existing account with that email
is made an approved admin; its password is kept unless --reset-password is given.

create-teacher and create-student ask for the password (or read USER_PASSWORD) and make the
account already approved. --school is the school's name or id; add --emirate when two schools
share a name. Grades are written as on the site ("Grade 9", "KG 1", "Pre-KG") or by code (g9, kg1).

approve-all approves every pending teacher and student.
"""

import argparse
import asyncio
import getpass
import os
import re
import sys
import uuid
from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.service import AccountError, AccountService
from app.api.schemas.auth import ProfileIn
from app.api.schemas.schools import SchoolIn
from app.db.models import EMIRATES, GRADE_LEVELS, School, User, UserRole, UserStatus
from app.db.repositories.schools import SchoolRepository
from app.db.repositories.users import UserRepository
from app.db.session import SessionFactory
from app.notifications.service import NullNotifier
from app.schools.service import SchoolError, SchoolService
from app.security import hash_password

MIN_PASSWORD = 12  # admins
MIN_USER_PASSWORD = 8  # teachers and students, as on the sign-up form


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create-admin", help="Create or promote a website admin")
    create.add_argument("--email", required=True)
    create.add_argument("--name", default=None)
    create.add_argument("--reset-password", action="store_true")

    school = commands.add_parser("create-school", help="Create a school and its classes")
    school.add_argument("--name", required=True)
    school.add_argument("--emirate", required=True, choices=EMIRATES)
    school.add_argument("--curriculum", default=None)
    school.add_argument("--grades", nargs="+", required=True, help='e.g. "Grade 9" g10 kg1')

    teacher = commands.add_parser("create-teacher", help="Create an approved teacher")
    _person_args(teacher)
    teacher.add_argument("--grades", nargs="+", required=True, help="the classes they teach")

    student = commands.add_parser("create-student", help="Create an approved student")
    _person_args(student)
    student.add_argument("--grade", required=True, help="the student's class")

    approve = commands.add_parser("approve-all", help="Approve every pending teacher and student")
    approve.add_argument("--role", choices=[UserRole.teacher.value, UserRole.student.value])
    return parser.parse_args(argv)


def _person_args(command: argparse.ArgumentParser) -> None:
    command.add_argument("--email", required=True)
    command.add_argument("--name", default=None)
    command.add_argument("--school", required=True, help="school name or id")
    command.add_argument("--emirate", default=None, choices=EMIRATES)


def read_password(env: str = "ADMIN_PASSWORD", minimum: int = MIN_PASSWORD) -> str:
    password = os.environ.get(env) or getpass.getpass("Password: ")
    if len(password) < minimum:
        raise SystemExit(f"Use at least {minimum} characters.")
    return password


def _key(text: str) -> str:
    return re.sub(r"[\s_\-]+", "", text).lower()


_GRADES = {_key(k): gid for gid, code, name in GRADE_LEVELS for k in (code, name)}


def grade_ids(grades: list[str]) -> list[int]:
    """ "Grade 9", "g9", "KG 1", "kg1", "Pre-KG" → grade_levels ids, in the order given."""
    ids: list[int] = []
    for grade in grades:
        gid = _GRADES.get(_key(grade))
        if gid is None:
            known = ", ".join(name for _, _, name in GRADE_LEVELS)
            raise SystemExit(f"Unknown grade “{grade}”. Use one of: {known}.")
        if gid not in ids:
            ids.append(gid)
    return ids


async def _first_admin(session: AsyncSession) -> User | None:
    ids = await UserRepository(session).admin_ids()
    return await session.get(User, ids[0]) if ids else None


# --- admin


async def create_admin(email: str, name: str | None, password: str | None) -> tuple[User, bool]:
    """Returns the admin and whether it was created (False: an existing account promoted)."""
    async with SessionFactory() as session, session.begin():
        repo = UserRepository(session)
        user = await repo.get_by_email(email)
        created = user is None
        if user is None:
            if password is None:
                raise SystemExit("A new admin needs a password.")
            user = await repo.create(User(email=email, hashed_password=hash_password(password)))
        elif password is not None:
            user.hashed_password = hash_password(password)
        user.role = UserRole.admin.value
        user.status = UserStatus.approved.value
        user.class_id = None  # only students have a class
        user.is_active = True
        if name:
            user.full_name = name
        await session.flush()
    return user, created


# --- schools


async def create_school(
    name: str, emirate: str, grades: list[str], curriculum: str | None = None
) -> School:
    try:
        body = SchoolIn(
            name=name, emirate=emirate, curriculum=curriculum, grade_level_ids=grade_ids(grades)
        )
    except ValidationError as exc:
        raise SystemExit(exc.errors()[0]["msg"]) from None
    async with SessionFactory() as session:
        admin = await _first_admin(session)
        if admin is None:
            raise SystemExit("Create the website admin first (create-admin).")
        try:
            return await SchoolService(session).create(admin, body)
        except SchoolError as exc:
            raise SystemExit(str(exc)) from None


async def _find_school(session: AsyncSession, school: str, emirate: str | None) -> School:
    repo = SchoolRepository(session)
    try:
        by_id = await repo.get_school(uuid.UUID(school))
        found = [by_id] if by_id is not None else []
    except ValueError:
        found = await repo.schools_named(school, emirate)
    if not found:
        raise SystemExit(f"No school “{school}”. Create it first (create-school).")
    if len(found) > 1:
        where = ", ".join(s.emirate for s in found)
        raise SystemExit(f"Several schools are named “{school}” ({where}); add --emirate.")
    return found[0]


async def _classes_of(session: AsyncSession, school: School, grades: list[str]) -> list[uuid.UUID]:
    wanted = grade_ids(grades)
    classes = await SchoolRepository(session).classes_of_school(school.id)
    by_grade = {c.grade_level_id: c.id for c in classes}
    names = {gid: name for gid, _, name in GRADE_LEVELS}
    missing = [names[g] for g in wanted if g not in by_grade]
    if missing:
        raise SystemExit(f"{school.name} has no class for {', '.join(missing)}.")
    return [by_grade[g] for g in wanted]


# --- teachers and students


async def create_member(
    role: UserRole,
    email: str,
    name: str | None,
    password: str,
    school: str,
    grades: list[str],
    emirate: str | None = None,
) -> User:
    """A teacher (one or more classes) or a student (one class), already approved."""
    async with SessionFactory() as session, session.begin():
        repo = UserRepository(session)
        if await repo.get_by_email(email) is not None:
            raise SystemExit(f"An account with {email} already exists.")
        found = await _find_school(session, school, emirate)
        class_ids = await _classes_of(session, found, grades)
        try:
            profile = ProfileIn.model_validate(
                {"role": role.value, "school_id": found.id, "class_ids": class_ids}
            )
        except ValidationError as exc:
            raise SystemExit(exc.errors()[0]["msg"]) from None
        user = await repo.create(
            User(
                email=email,
                full_name=name,
                hashed_password=hash_password(password),
                role=role.value,
                status=UserStatus.incomplete.value,
            )
        )
        try:
            await AccountService(session, NullNotifier()).apply_profile(user, profile)
        except AccountError as exc:
            raise SystemExit(str(exc)) from None
        admin = await _first_admin(session)
        _approve(user, admin)
        await session.flush()
    return user


def _approve(user: User, admin: User | None) -> None:
    user.status = UserStatus.approved.value
    user.reviewed_by = admin.id if admin else None
    user.reviewed_at = datetime.now(UTC)


async def approve_all(role: str | None = None) -> list[User]:
    """Approve every pending teacher and student (or only one role)."""
    async with SessionFactory() as session, session.begin():
        users = await UserRepository(session).pending_members(role)
        admin = await _first_admin(session)
        for user in users:
            _approve(user, admin)
        await session.flush()
    return users


# --- entry point


def main(argv: list[str] | None = None) -> None:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.command == "create-admin":
        needs_password = args.reset_password
        if not needs_password:
            needs_password = asyncio.run(_exists(args.email)) is False
        password = read_password() if needs_password else None
        user, created = asyncio.run(create_admin(args.email, args.name, password))
        print(f"{'Created' if created else 'Promoted'} admin {user.email}")
    elif args.command == "create-school":
        school = asyncio.run(create_school(args.name, args.emirate, args.grades, args.curriculum))
        print(f"Created school {school.name} ({school.emirate}) id={school.id}")
        for school_class in sorted(school.classes, key=lambda c: c.grade_level_id):
            print(f"  {school_class.grade_level.name}: class id={school_class.id}")
    elif args.command in ("create-teacher", "create-student"):
        role = UserRole.teacher if args.command == "create-teacher" else UserRole.student
        grades = args.grades if role is UserRole.teacher else [args.grade]
        password = read_password("USER_PASSWORD", MIN_USER_PASSWORD)
        user = asyncio.run(
            create_member(role, args.email, args.name, password, args.school, grades, args.emirate)
        )
        print(f"Created approved {role.value} {user.email}")
    elif args.command == "approve-all":
        users = asyncio.run(approve_all(args.role))
        for user in users:
            print(f"Approved {user.role} {user.email}")
        print(f"{len(users)} account(s) approved")


async def _exists(email: str) -> bool:
    async with SessionFactory() as session:
        return await UserRepository(session).get_by_email(email) is not None


if __name__ == "__main__":
    main()
