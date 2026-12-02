"""Sign-in with email and password, given by an administrator.

- users.password_hash: scrypt hash (never the password itself)
- users.password_must_change: set when an administrator gives or resets a password; the person must choose
  their own at the next sign-in
- users.failed_logins, users.locked_until: five wrong passwords in a row lock the account for 15 minutes
- users.password_changed_at

Google sign-in stays in the code, switched off unless GOOGLE_SIGN_IN=true.

Revision ID: 0013
Revises: 0012
Created: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("password_hash", sa.Text(), nullable=True), schema="ar")
    op.add_column(
        "users",
        sa.Column("password_must_change", sa.Boolean(), server_default="false", nullable=False),
        schema="ar",
    )
    op.add_column(
        "users", sa.Column("failed_logins", sa.Integer(), server_default="0", nullable=False), schema="ar"
    )
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True), schema="ar")
    op.add_column(
        "users", sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True), schema="ar"
    )


def downgrade() -> None:
    for column in (
        "password_changed_at",
        "locked_until",
        "failed_logins",
        "password_must_change",
        "password_hash",
    ):
        op.drop_column("users", column, schema="ar")
