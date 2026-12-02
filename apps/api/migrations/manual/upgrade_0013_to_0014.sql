-- AR Operations Portal: database update from version 0013 to 0014.
-- For the Supabase SQL Editor, when `alembic upgrade head` can't be run from your PC.
-- (At 0011? Run upgrade_0011_to_0013.sql first.) Run it once. It stops without changing anything if the
-- database isn't at 0013.
BEGIN;

DO $$
BEGIN
  IF (SELECT version_num FROM ar.alembic_version) <> '0013' THEN
    RAISE EXCEPTION 'This database is at %, not 0013. Nothing was changed.',
      (SELECT version_num FROM ar.alembic_version);
  END IF;
END $$;

-- Uploads already deleted permanently are removed; the audit log keeps their label and file name.
INSERT INTO ar.audit_events (action, entity_type, entity_id, actor_user_id, practice_id, after, request_id)
SELECT 'upload.removed', 'upload', id::text, purged_by, practice_id,
       jsonb_build_object(
           'upload', 'UPL-' || lpad(number::text, 6, '0'),
           'file_name', file_name,
           'uploaded_at', created_at,
           'delete_reason', delete_reason
       ),
       'migration:0014'
FROM ar.uploads WHERE status = 'purged';

UPDATE ar.upload_rows SET target_claim_id = NULL
  WHERE target_claim_id IN (SELECT id FROM ar.claims WHERE upload_id IN (SELECT id FROM ar.uploads WHERE status = 'purged'));
UPDATE ar.upload_rows SET result_claim_id = NULL
  WHERE result_claim_id IN (SELECT id FROM ar.claims WHERE upload_id IN (SELECT id FROM ar.uploads WHERE status = 'purged'));
DELETE FROM ar.claims WHERE upload_id IN (SELECT id FROM ar.uploads WHERE status = 'purged');
DELETE FROM ar.claim_prints WHERE upload_id IN (SELECT id FROM ar.uploads WHERE status = 'purged');
DELETE FROM ar.notifications
  WHERE link IN (SELECT '/uploads/' || id::text FROM ar.uploads WHERE status = 'purged');
DELETE FROM ar.uploads WHERE status = 'purged';

ALTER TABLE ar.uploads DROP CONSTRAINT IF EXISTS ck_uploads_status_valid;
ALTER TABLE ar.uploads ADD CONSTRAINT ck_uploads_status_valid CHECK (status IN
  ('processing', 'preview', 'submitted', 'committed', 'rejected', 'discarded', 'reversed', 'deleted', 'failed'));
ALTER TABLE ar.uploads DROP CONSTRAINT fk_uploads_purged_by_users;
ALTER TABLE ar.uploads DROP COLUMN purged_at;
ALTER TABLE ar.uploads DROP COLUMN purged_by;

UPDATE ar.alembic_version SET version_num = '0014';
COMMIT;

SELECT version_num FROM ar.alembic_version;
