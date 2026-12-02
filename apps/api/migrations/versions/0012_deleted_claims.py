"""Deleted Claims: a committed upload's claims can be moved to Deleted Claims, restored, or deleted for good.

- claims.deleted_at, claims.deleted_by: set while a claim is in Deleted Claims. It leaves every list, count,
  report and dashboard, but nothing about it is lost yet
- claims.deleted_fingerprint, claim_prints.deleted_fingerprint: a line's fingerprint, kept while its claim is
  deleted. The fingerprint itself is freed, so the same line can be uploaded again; a restore puts it back
- uploads.deleted_by, deleted_at, delete_reason: who moved the upload's claims to Deleted Claims, and why
- uploads.purged_by, purged_at: who deleted them permanently. The upload's record stays (who uploaded which
  file, and when, is never lost); its claims, their notes and EOB files, its lines and its original file are
  removed
- upload statuses "deleted" (in Deleted Claims) and "purged" (deleted permanently)
- claims.delete (move to Deleted Claims and restore: Portal Owner, Organization Admin) and
  claims.purge (delete permanently: Portal Owner)

Revision ID: 0012
Revises: 0011
Created: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = (
    "processing",
    "preview",
    "submitted",
    "committed",
    "rejected",
    "discarded",
    "reversed",
    "deleted",
    "purged",
    "failed",
)
OLD_STATUSES = (
    "processing",
    "preview",
    "submitted",
    "committed",
    "rejected",
    "discarded",
    "reversed",
    "failed",
)
PERMISSIONS = [
    (
        "claims.delete",
        "Move a committed upload's claims to Deleted Claims, and restore them",
        ("system_admin", "org_admin"),
    ),
    (
        "claims.purge",
        "Delete claims in Deleted Claims permanently (cannot be undone)",
        ("system_admin",),
    ),
]


def upgrade() -> None:
    op.add_column("claims", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True), schema="ar")
    op.add_column("claims", sa.Column("deleted_by", sa.Uuid(), nullable=True), schema="ar")
    op.add_column("claims", sa.Column("deleted_fingerprint", sa.Text(), nullable=True), schema="ar")
    op.create_foreign_key(
        op.f("fk_claims_deleted_by_users"),
        "claims",
        "users",
        ["deleted_by"],
        ["id"],
        source_schema="ar",
        referent_schema="ar",
    )
    op.create_index(op.f("ix_claims_deleted_at"), "claims", ["deleted_at"], unique=False, schema="ar")
    op.add_column("claim_prints", sa.Column("deleted_fingerprint", sa.Text(), nullable=True), schema="ar")

    op.add_column("uploads", sa.Column("deleted_by", sa.Uuid(), nullable=True), schema="ar")
    op.add_column("uploads", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True), schema="ar")
    op.add_column("uploads", sa.Column("delete_reason", sa.Text(), nullable=True), schema="ar")
    op.add_column("uploads", sa.Column("purged_by", sa.Uuid(), nullable=True), schema="ar")
    op.add_column("uploads", sa.Column("purged_at", sa.DateTime(timezone=True), nullable=True), schema="ar")
    for column in ("deleted_by", "purged_by"):
        op.create_foreign_key(
            op.f(f"fk_uploads_{column}_users"),
            "uploads",
            "users",
            [column],
            ["id"],
            source_schema="ar",
            referent_schema="ar",
        )
    _statuses(STATUSES)

    for key, description, roles in PERMISSIONS:
        op.execute(
            sa.text(
                "INSERT INTO ar.permissions (key, module, description) VALUES (:k, 'claims', :d)"
            ).bindparams(k=key, d=description)
        )
        role_list = ", ".join(f"'{r}'" for r in roles)
        op.execute(
            sa.text(
                f"INSERT INTO ar.role_permissions (role_id, permission_key) "
                f"SELECT id, :k FROM ar.roles WHERE key IN ({role_list})"
            ).bindparams(k=key)
        )


def downgrade() -> None:
    op.execute("DELETE FROM ar.permissions WHERE key IN ('claims.delete', 'claims.purge')")  # grants cascade
    # Without Deleted Claims, the nearest earlier state is a reversed upload: its claims stay out of sight.
    op.execute("UPDATE ar.claims SET withdrawn_at = deleted_at WHERE deleted_at IS NOT NULL")
    op.execute("UPDATE ar.uploads SET status = 'reversed' WHERE status IN ('deleted', 'purged')")
    _statuses(OLD_STATUSES)
    for column in ("purged_by", "deleted_by"):
        op.drop_constraint(op.f(f"fk_uploads_{column}_users"), "uploads", schema="ar", type_="foreignkey")
    for column in ("purged_at", "purged_by", "delete_reason", "deleted_at", "deleted_by"):
        op.drop_column("uploads", column, schema="ar")
    op.drop_column("claim_prints", "deleted_fingerprint", schema="ar")
    op.drop_index(op.f("ix_claims_deleted_at"), table_name="claims", schema="ar")
    op.drop_constraint(op.f("fk_claims_deleted_by_users"), "claims", schema="ar", type_="foreignkey")
    for column in ("deleted_fingerprint", "deleted_by", "deleted_at"):
        op.drop_column("claims", column, schema="ar")


def _statuses(allowed: tuple[str, ...]) -> None:
    op.execute("ALTER TABLE ar.uploads DROP CONSTRAINT IF EXISTS ck_uploads_status_valid")
    op.execute(f"ALTER TABLE ar.uploads ADD CONSTRAINT ck_uploads_status_valid CHECK (status IN {allowed})")
