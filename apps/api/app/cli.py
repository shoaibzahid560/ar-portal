"""
Maintenance commands, run from apps/api against the database in DATABASE_URL:

    .venv\\Scripts\\python -m app.cli create-admin you@company.com "Your Name"
    .venv\\Scripts\\python -m app.cli set-password you@company.com

There is deliberately no web endpoint for creating the first System Administrator. set-password asks for the
password twice without showing it, and also unlocks the account. Everyone else gets a temporary password from
an administrator in Users (or Clients).
"""

import argparse
import asyncio
import getpass
import sys

import app.models  # noqa: F401 - registers every table, so links between tables resolve
from app.core import audit
from app.core.db import get_sessionmaker
from app.core.passwords import problem_with
from app.modules.auth import repository
from app.modules.auth.service import set_password
from app.modules.users.models import User

ADMIN_ROLE = "system_admin"


async def create_admin(email: str, full_name: str) -> str:
    sessionmaker = get_sessionmaker()
    if sessionmaker is None:
        raise SystemExit("DATABASE_URL is not set. Add it to apps/api/.env first.")
    email = email.strip().lower()

    async with sessionmaker() as db, db.begin():
        role = await repository.get_role_by_key(db, ADMIN_ROLE)
        if role is None:
            raise SystemExit("Roles are missing. Run `alembic upgrade head` first.")

        user = await repository.get_user_by_email(db, email)
        if user is None:
            user = User(email=email, full_name=full_name.strip(), role_id=role.id, status="active")
            db.add(user)
            await db.flush()
            audit.record(
                db,
                action="user.created",
                entity_type="user",
                entity_id=user.id,
                after={"email": email, "role": ADMIN_ROLE, "status": "active"},
                request_id="cli:create-admin",
            )
            return f"Created System Administrator {email}."

        if user.role_id == role.id and user.status == "active":
            return f"{email} is already an active System Administrator. Nothing changed."

        before = {"role_id": user.role_id, "status": user.status}
        user.role_id, user.status = role.id, "active"
        audit.record(
            db,
            action="user.updated",
            entity_type="user",
            entity_id=user.id,
            before=before,
            after={"role": ADMIN_ROLE, "status": "active"},
            request_id="cli:create-admin",
        )
        return f"{email} is now an active System Administrator."


async def set_user_password(email: str, password: str) -> str:
    sessionmaker = get_sessionmaker()
    if sessionmaker is None:
        raise SystemExit("DATABASE_URL is not set. Add it to apps/api/.env first.")
    email = email.strip().lower()
    if problem := problem_with(password, email):
        raise SystemExit(problem)
    async with sessionmaker() as db, db.begin():
        user = await repository.get_user_by_email(db, email)
        if user is None:
            raise SystemExit(f"No account for {email}. Run create-admin first, or add the person in Users.")
        set_password(user, password, temporary=False)
        audit.record(
            db,
            action="user.password_reset",
            entity_type="user",
            entity_id=user.id,
            request_id="cli:set-password",
        )
        return f"Password set for {email}. Sign in with it at the portal's login page."


def _ask_password() -> str:
    first = getpass.getpass("New password (at least 10 characters, not shown): ")
    if getpass.getpass("Type it again: ") != first:
        raise SystemExit("The two passwords are different. Nothing changed.")
    return first


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="Create or restore the System Administrator account")
    admin.add_argument("email")
    admin.add_argument("full_name")
    password = commands.add_parser("set-password", help="Set someone's password and unlock the account")
    password.add_argument("email")
    args = parser.parse_args(argv)

    if args.command == "create-admin":
        print(asyncio.run(create_admin(args.email, args.full_name)))
        print(
            f"Next, give the account a password: python -m app.cli set-password {args.email.strip().lower()}"
        )
    elif args.command == "set-password":
        print(asyncio.run(set_user_password(args.email, _ask_password())))


if __name__ == "__main__":
    main(sys.argv[1:])
