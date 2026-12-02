"""Deleting permanently now removes the upload itself, not only its claims.

- Uploads already deleted permanently (status "purged") are removed, with their lines and row errors. The
  audit log gets an "upload.removed" entry for each, keeping its label and file name (the log can't be
  changed, and holds no patient details).
- uploads.purged_by and uploads.purged_at, and the "purged" status, are no longer needed.

Revision ID: 0014
Revises: 0013
Created: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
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
    "deleted",
    "purged",
    "failed",
)
PURGED = "SELECT id FROM ar.uploads WHERE status = 'purged'"
LEFTOVER = f"SELECT id FROM ar.claims WHERE upload_id IN ({PURGED})"


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO ar.audit_events
            (action, entity_type, entity_id, actor_user_id, practice_id, after, request_id)
        SELECT 'upload.removed', 'upload', id::text, purged_by, practice_id,
               jsonb_build_object(
                   'upload', 'UPL-' || lpad(number::text, 6, '0'),
                   'file_name', file_name,
                   'uploaded_at', created_at,
                   'delete_reason', delete_reason
               ),
               'migration:0014'
        FROM ar.uploads WHERE status = 'purged'
        """
    )
    # Their claims are already gone; anything left that still names such an upload goes with it.
    op.execute(f"UPDATE ar.upload_rows SET target_claim_id = NULL WHERE target_claim_id IN ({LEFTOVER})")
    op.execute(f"UPDATE ar.upload_rows SET result_claim_id = NULL WHERE result_claim_id IN ({LEFTOVER})")
    op.execute(f"DELETE FROM ar.claims WHERE upload_id IN ({PURGED})")
    op.execute(f"DELETE FROM ar.claim_prints WHERE upload_id IN ({PURGED})")
    op.execute(
        "DELETE FROM ar.notifications WHERE link IN "
        "(SELECT '/uploads/' || id::text FROM ar.uploads WHERE status = 'purged')"
    )
    op.execute("DELETE FROM ar.uploads WHERE status = 'purged'")  # lines and row errors cascade

    _statuses(STATUSES)
    op.drop_constraint(op.f("fk_uploads_purged_by_users"), "uploads", schema="ar", type_="foreignkey")
    op.drop_column("uploads", "purged_at", schema="ar")
    op.drop_column("uploads", "purged_by", schema="ar")


def downgrade() -> None:
    op.add_column("uploads", sa.Column("purged_by", sa.Uuid(), nullable=True), schema="ar")
    op.add_column("uploads", sa.Column("purged_at", sa.DateTime(timezone=True), nullable=True), schema="ar")
    op.create_foreign_key(
        op.f("fk_uploads_purged_by_users"),
        "uploads",
        "users",
        ["purged_by"],
        ["id"],
        source_schema="ar",
        referent_schema="ar",
    )
    _statuses(OLD_STATUSES)  # uploads removed by the upgrade are not brought back


def _statuses(allowed: tuple[str, ...]) -> None:
    op.execute("ALTER TABLE ar.uploads DROP CONSTRAINT IF EXISTS ck_uploads_status_valid")
    op.execute(f"ALTER TABLE ar.uploads ADD CONSTRAINT ck_uploads_status_valid CHECK (status IN {allowed})")
