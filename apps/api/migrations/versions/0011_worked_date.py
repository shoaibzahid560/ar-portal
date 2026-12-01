"""Worked date: a separate field from the follow-up date.

- claims.worked_date: the day the claim was last worked, entered by whoever worked it. The follow-up date
  stays the day it should next be worked. Existing follow-up dates are left as they are.

Revision ID: 0011
Revises: 0010
Created: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("claims", sa.Column("worked_date", sa.Date(), nullable=True), schema="ar")


def downgrade() -> None:
    op.drop_column("claims", "worked_date", schema="ar")
