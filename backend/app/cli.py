"""Admin tasks outside the API (spec 016 AC-6).

    uv run python -m app.cli create-admin --email admin@school.ae --name "Site Admin"

Asks for the password (or reads ADMIN_PASSWORD). An existing account with that email is made an
approved admin; its password is kept unless --reset-password is given.
"""

import argparse
import asyncio
import getpass
import os
import sys

from app.db.models import User, UserRole, UserStatus
from app.db.repositories.users import UserRepository
from app.db.session import SessionFactory
from app.security import hash_password

MIN_PASSWORD = 12


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-admin", help="Create or promote a website admin")
    create.add_argument("--email", required=True)
    create.add_argument("--name", default=None)
    create.add_argument("--reset-password", action="store_true")
    return parser.parse_args(argv)


def read_password() -> str:
    password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Password: ")
    if len(password) < MIN_PASSWORD:
        raise SystemExit(f"Use at least {MIN_PASSWORD} characters.")
    return password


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


def main(argv: list[str] | None = None) -> None:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.command == "create-admin":
        needs_password = args.reset_password
        if not needs_password:
            needs_password = asyncio.run(_exists(args.email)) is False
        password = read_password() if needs_password else None
        user, created = asyncio.run(create_admin(args.email, args.name, password))
        print(f"{'Created' if created else 'Promoted'} admin {user.email}")


async def _exists(email: str) -> bool:
    async with SessionFactory() as session:
        return await UserRepository(session).get_by_email(email) is not None


if __name__ == "__main__":
    main()
