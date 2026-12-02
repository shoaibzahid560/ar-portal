-- AR Operations Portal: database update from version 0011 to 0013.
-- For the Supabase SQL Editor, when `alembic upgrade head` can't be run from your PC.
-- Run it once. It stops without changing anything if the database isn't at 0011.
BEGIN;

DO $$
BEGIN
  IF (SELECT version_num FROM ar.alembic_version) <> '0011' THEN
    RAISE EXCEPTION 'This database is at %, not 0011. Nothing was changed.',
      (SELECT version_num FROM ar.alembic_version);
  END IF;
END $$;

-- 0012: Deleted Claims
ALTER TABLE ar.claims ADD COLUMN deleted_at timestamptz;
ALTER TABLE ar.claims ADD COLUMN deleted_by uuid;
ALTER TABLE ar.claims ADD COLUMN deleted_fingerprint text;
ALTER TABLE ar.claims ADD CONSTRAINT fk_claims_deleted_by_users FOREIGN KEY (deleted_by) REFERENCES ar.users (id);
CREATE INDEX ix_claims_deleted_at ON ar.claims (deleted_at);
ALTER TABLE ar.claim_prints ADD COLUMN deleted_fingerprint text;
ALTER TABLE ar.uploads ADD COLUMN deleted_by uuid;
ALTER TABLE ar.uploads ADD COLUMN deleted_at timestamptz;
ALTER TABLE ar.uploads ADD COLUMN delete_reason text;
ALTER TABLE ar.uploads ADD COLUMN purged_by uuid;
ALTER TABLE ar.uploads ADD COLUMN purged_at timestamptz;
ALTER TABLE ar.uploads ADD CONSTRAINT fk_uploads_deleted_by_users FOREIGN KEY (deleted_by) REFERENCES ar.users (id);
ALTER TABLE ar.uploads ADD CONSTRAINT fk_uploads_purged_by_users FOREIGN KEY (purged_by) REFERENCES ar.users (id);
ALTER TABLE ar.uploads DROP CONSTRAINT IF EXISTS ck_uploads_status_valid;
ALTER TABLE ar.uploads ADD CONSTRAINT ck_uploads_status_valid CHECK (status IN
  ('processing', 'preview', 'submitted', 'committed', 'rejected', 'discarded', 'reversed', 'deleted', 'purged', 'failed'));
INSERT INTO ar.permissions (key, module, description) VALUES
  ('claims.delete', 'claims', 'Move a committed upload''s claims to Deleted Claims, and restore them'),
  ('claims.purge', 'claims', 'Delete claims in Deleted Claims permanently (cannot be undone)');
INSERT INTO ar.role_permissions (role_id, permission_key)
  SELECT id, 'claims.delete' FROM ar.roles WHERE key IN ('system_admin', 'org_admin');
INSERT INTO ar.role_permissions (role_id, permission_key)
  SELECT id, 'claims.purge' FROM ar.roles WHERE key = 'system_admin';

-- 0013: email and password sign-in
ALTER TABLE ar.users ADD COLUMN password_hash text;
ALTER TABLE ar.users ADD COLUMN password_must_change boolean NOT NULL DEFAULT false;
ALTER TABLE ar.users ADD COLUMN failed_logins integer NOT NULL DEFAULT 0;
ALTER TABLE ar.users ADD COLUMN locked_until timestamptz;
ALTER TABLE ar.users ADD COLUMN password_changed_at timestamptz;

UPDATE ar.alembic_version SET version_num = '0013';
COMMIT;

SELECT version_num FROM ar.alembic_version;
