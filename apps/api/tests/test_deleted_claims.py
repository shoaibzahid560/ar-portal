"""Deleted Claims: move a committed upload's claims there, restore them, or delete them permanently."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.auth_helpers import app_uses_test_database, browser_for
from tests.db import give_role, migrate_fresh, requires_database, run_sql
from tests.upload_helpers import preview, upload_and_commit

pytestmark = requires_database

OWNER, LEAD, ADMIN = "owner@example.com", "lead@example.com", "admin@example.com"
HEADER = "Patient,Service Date,Subscriber ID,Insurance Carrier,Billed\n"


def one(sql: str) -> object:
    [(value,)] = run_sql(sql)
    return value


def pid() -> str:
    return str(one("SELECT id FROM ar.practices WHERE name = 'Irie Dental'"))


def sheet(*lines: str) -> bytes:
    return (HEADER + "\n".join(lines) + "\n").encode()


def stored(key: str) -> Path:
    return Path(os.environ["LOCAL_STORAGE_DIR"]) / key


@pytest.fixture(scope="module", autouse=True)
def database() -> Iterator[None]:
    migrate_fresh()
    for statement in (
        f"""
        INSERT INTO ar.users (email, full_name, role_id)
        SELECT v.email, v.name, r.id
        FROM (VALUES ('{OWNER}', 'Owner', 'system_admin'),
                     ('{LEAD}', 'Lead', 'ar_lead'),
                     ('{ADMIN}', 'Admin', 'org_admin')) AS v(email, name, role_key)
        JOIN ar.roles r ON r.key = v.role_key
        """,
        "INSERT INTO ar.practices (name, import_code) VALUES ('Irie Dental', 'IRIE')",
        f"""
        INSERT INTO ar.user_practices (user_id, practice_id)
        SELECT u.id, p.id FROM ar.users u, ar.practices p WHERE u.email = '{LEAD}'
        """,
    ):
        run_sql(statement, commit=True)
    give_role(LEAD, "claim_importer")
    with app_uses_test_database():
        yield


@pytest.fixture
def people(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, TestClient, TestClient]:
    return browser_for(monkeypatch, LEAD), browser_for(monkeypatch, ADMIN), browser_for(monkeypatch, OWNER)


def test_deleting_an_upload_moves_its_claims_out_of_sight_and_restore_brings_them_back(people: tuple) -> None:
    lead, admin, owner = people
    batch = upload_and_commit(
        lead,
        admin,
        pid(),
        "IRIE_delete.csv",
        sheet("Delete Patient,10-01-26,1,Aetna,10", "Delete Other,10-02-26,2,Aetna,20"),
    )
    claim_id = one("SELECT id FROM ar.claims WHERE patient_name = 'Delete Patient'")
    owner.patch(f"/api/claims/{claim_id}", json={"claim_status": "Denied", "worked_date": "2026-11-30"})
    owner.post(f"/api/claims/{claim_id}/notes", json={"body": "Called the payer."})
    before = owner.get("/api/claims/summary").json()

    no_reason = admin.post(f"/api/uploads/{batch['id']}/delete", json={"reason": ""})
    not_allowed = lead.post(f"/api/uploads/{batch['id']}/delete", json={"reason": "Wrong practice's file"})
    deleted = admin.post(f"/api/uploads/{batch['id']}/delete", json={"reason": "Wrong practice's file"})

    assert no_reason.status_code == 400
    assert not_allowed.status_code == 403  # only the Portal Owner and Organization Admins delete
    assert deleted.status_code == 200, deleted.text
    body = deleted.json()
    assert body["status"] == "deleted" and body["deleted_by"]["name"] == "Admin"
    assert body["actions"]["can_restore"] is True and body["actions"]["can_purge"] is False
    # Out of every list, count and claim page; the dashboard total drops by two.
    assert owner.get("/api/claims", params={"q": "Delete"}).json()["total"] == 0
    assert owner.get(f"/api/claims/{claim_id}").status_code == 404
    assert owner.get("/api/claims/summary").json()["total"] == before["total"] - 2
    assert owner.get("/api/claims/counts").json()["deleted"] == 2
    assert "deleted" not in lead.get("/api/claims/counts").json()  # no Deleted Claims for the lead
    # Listed in Deleted Claims, with the worked claim flagged.
    [listed] = admin.get("/api/uploads/deleted").json()
    assert (listed["claim_count"], listed["worked_count"]) == (2, 1)
    claims = admin.get(f"/api/uploads/{batch['id']}/deleted-claims").json()
    assert {c["patient_name"]: c["worked"] for c in claims} == {"Delete Patient": True, "Delete Other": False}
    assert lead.get("/api/uploads/deleted").status_code == 403

    restored = admin.post(f"/api/uploads/{batch['id']}/restore")

    assert restored.json()["status"] == "committed" and restored.json()["deleted_by"] is None
    claim = owner.get(f"/api/claims/{claim_id}").json()
    assert claim["claim_status"] == "Denied" and claim["worked_date"] == "2026-11-30"
    assert [n["body"] for n in claim["notes"]] == ["Called the payer."]
    assert owner.get("/api/claims/summary").json()["total"] == before["total"]
    assert admin.get("/api/uploads/deleted").json() == []
    # The lines are recognised again: the same sheet is "already in the system".
    again = preview(lead, pid(), "IRIE_delete_again.csv", sheet("Delete Patient,10-01-26,1,Aetna,10"))
    assert again["duplicate_rows"] == 1
    lead.post(f"/api/uploads/{again['id']}/discard")
    actions = {a for (a,) in run_sql("SELECT action FROM ar.audit_events WHERE action LIKE 'upload.%'")}
    assert {"upload.deleted", "upload.restored"} <= actions


def test_a_deleted_upload_frees_its_lines_and_cannot_be_restored_over_a_new_copy(people: tuple) -> None:
    lead, admin, owner = people
    data = sheet("Twice Patient,10-03-26,3,Aetna,30")
    first = upload_and_commit(lead, admin, pid(), "IRIE_twice.csv", data)
    admin.post(f"/api/uploads/{first['id']}/delete", json={"reason": "Uploading a corrected copy"})

    second = upload_and_commit(lead, admin, pid(), "IRIE_twice_fixed.csv", data)
    blocked = admin.post(f"/api/uploads/{first['id']}/restore")

    assert second["created_claims"] == 1  # the line was free to come in again
    assert blocked.status_code == 409 and "CLM-" in blocked.json()["detail"]
    assert owner.get("/api/claims", params={"q": "Twice Patient"}).json()["total"] == 1


def test_only_the_portal_owner_deletes_permanently_and_everything_goes(people: tuple) -> None:
    lead, admin, owner = people
    batch = upload_and_commit(
        lead, admin, pid(), "IRIE_purge.csv", sheet("Purge Patient,10-04-26,4,Aetna,40")
    )
    claim_id = one("SELECT id FROM ar.claims WHERE patient_name = 'Purge Patient'")
    number = one(f"SELECT number FROM ar.claims WHERE id = '{claim_id}'")
    owner.post(f"/api/claims/{claim_id}/notes", json={"body": "A note that goes too."})
    owner.post(
        f"/api/claims/{claim_id}/eob", files={"file": ("eob.pdf", b"%PDF-1.4 sample", "application/pdf")}
    )
    eob_key = str(one(f"SELECT eob_storage_key FROM ar.claims WHERE id = '{claim_id}'"))
    file_key = str(one(f"SELECT storage_key FROM ar.uploads WHERE id = '{batch['id']}'"))
    assert stored(eob_key).exists() and stored(file_key).exists()

    too_early = owner.post(f"/api/uploads/{batch['id']}/purge")  # still committed
    admin.post(f"/api/uploads/{batch['id']}/delete", json={"reason": "Test data, not real"})
    by_admin = admin.post(f"/api/uploads/{batch['id']}/purge")
    purged = owner.post(f"/api/uploads/{batch['id']}/purge")

    assert too_early.status_code == 400
    assert by_admin.status_code == 403
    assert purged.status_code == 200, purged.text
    assert purged.json()["purged_claims"] == 1
    # Everything is gone: the upload itself, its claims, notes, lines and both files.
    assert one(f"SELECT count(*) FROM ar.uploads WHERE id = '{batch['id']}'") == 0
    assert one(f"SELECT count(*) FROM ar.claims WHERE id = '{claim_id}'") == 0
    assert one(f"SELECT count(*) FROM ar.claim_notes WHERE claim_id = '{claim_id}'") == 0
    assert one(f"SELECT count(*) FROM ar.upload_rows WHERE upload_id = '{batch['id']}'") == 0
    assert not stored(eob_key).exists() and not stored(file_key).exists()
    assert owner.get(f"/api/uploads/{batch['id']}").status_code == 404
    for view in ("all", "deleted"):
        listed = owner.get("/api/uploads", params={"view": view}).json()
        assert batch["id"] not in {u["id"] for u in listed}
    # Only the audit log keeps a record, with the upload's label and file name but no patient details.
    after = one(
        f"SELECT after FROM ar.audit_events WHERE action = 'upload.purged' AND entity_id = '{batch['id']}'"
    )
    assert after["upload"] == batch["number"] and after["file_name"] == "IRIE_purge.csv"  # type: ignore[index]
    assert after["purged_claims"] == 1 and after["files_removed"] == 2  # type: ignore[index]
    assert "Purge Patient" not in str(after)
    history = owner.get(
        "/api/audit-events", params={"entity_type": "upload", "entity_id": batch["id"]}
    ).json()
    assert {e["label"] for e in history["events"]} == {f"{batch['number']} (deleted)"}  # even earlier steps
    assert all(e["link"] is None for e in history["events"])
    claim_history = owner.get(
        "/api/audit-events", params={"entity_type": "claim", "entity_id": str(claim_id)}
    )
    assert {e["label"] for e in claim_history.json()["events"]} == {f"CLM-{number:06d} (deleted)"}


def test_purging_clears_other_uploads_references_to_its_claims(people: tuple) -> None:
    lead, admin, owner = people
    first = upload_and_commit(lead, admin, pid(), "IRIE_ref.csv", sheet("Ref Patient,10-05-26,5,Aetna,50"))
    # A later sheet updates that claim (a changed amount for the same visit).
    later = upload_and_commit(
        lead, admin, pid(), "IRIE_ref_update.csv", sheet("Ref Patient,10-05-26,5,Aetna,55"), decision="update"
    )
    assert later["updated_claims"] == 1
    admin.post(f"/api/uploads/{first['id']}/delete", json={"reason": "Removing test rows"})
    # The updated line belonged to the deleted claim, so it may come in again as new.
    again = preview(
        lead,
        pid(),
        "IRIE_ref_again.csv",
        sheet("Ref Patient,10-05-26,5,Aetna,55", "Ref Extra,10-07-26,7,Aetna,7"),
    )
    assert (again["new_rows"], again["duplicate_rows"]) == (2, 0)
    lead.post(f"/api/uploads/{again['id']}/discard")

    purged = owner.post(f"/api/uploads/{first['id']}/purge")

    assert purged.status_code == 200, purged.text
    assert one("SELECT count(*) FROM ar.claims WHERE patient_name = 'Ref Patient'") == 0
    assert one(f"SELECT target_claim_id FROM ar.upload_rows WHERE upload_id = '{later['id']}'") is None
    assert owner.get(f"/api/uploads/{later['id']}/rows").status_code == 200


def test_deleted_uploads_appear_only_in_the_deleted_view(people: tuple) -> None:
    lead, admin, owner = people
    batch = upload_and_commit(
        lead, admin, pid(), "IRIE_views.csv", sheet("Views Patient,10-08-26,8,Aetna,80")
    )
    before = owner.get("/api/uploads/counts").json()
    admin.post(f"/api/uploads/{batch['id']}/delete", json={"reason": "Checking the views"})

    every = {u["id"] for u in owner.get("/api/uploads", params={"view": "all"}).json()}
    deleted = {u["id"] for u in owner.get("/api/uploads", params={"view": "deleted"}).json()}
    after = owner.get("/api/uploads/counts").json()

    assert batch["id"] not in every and batch["id"] in deleted
    assert (after["all"], after["deleted"]) == (before["all"] - 1, before["deleted"] + 1)
    assert owner.get(f"/api/uploads/{batch['id']}").status_code == 200  # still opens, from the Deleted view
    admin.post(f"/api/uploads/{batch['id']}/restore")
    assert batch["id"] in {u["id"] for u in owner.get("/api/uploads", params={"view": "all"}).json()}


def test_uploads_that_were_not_committed_cannot_be_deleted(people: tuple) -> None:
    lead, admin, _ = people
    shown = preview(lead, pid(), "IRIE_open.csv", sheet("Open Patient,10-06-26,6,Aetna,60"))

    attempt = admin.post(f"/api/uploads/{shown['id']}/delete", json={"reason": "Not committed yet"})

    assert attempt.status_code == 400
    lead.post(f"/api/uploads/{shown['id']}/discard")
