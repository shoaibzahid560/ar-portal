"""The worked date is its own field, separate from the follow-up date."""

from collections.abc import Iterator
from datetime import timedelta

import pytest

from app.core.clock import business_today
from tests.auth_helpers import app_uses_test_database, browser_for
from tests.db import give_role, migrate_fresh, requires_database, run_sql
from tests.upload_helpers import upload_and_commit

pytestmark = requires_database

OWNER, APPROVER, LEAD = "owner@example.com", "approver@example.com", "lead@example.com"
SHEET = (
    b"Patient,Service Date,Subscriber ID,Insurance Carrier,Billed\n"
    b"Worked Patient,09-01-26,701,Delta Dental,100\n"
)


def one(sql: str) -> object:
    [(value,)] = run_sql(sql)
    return value


@pytest.fixture(scope="module", autouse=True)
def database() -> Iterator[None]:
    migrate_fresh()
    for statement in (
        f"""
        INSERT INTO ar.users (email, full_name, role_id)
        SELECT v.email, v.name, r.id
        FROM (VALUES ('{OWNER}', 'Owner', 'system_admin'), ('{APPROVER}', 'Approver', 'org_admin'),
                     ('{LEAD}', 'Lead', 'ar_lead')) AS v(email, name, role_key)
        JOIN ar.roles r ON r.key = v.role_key
        """,
        "INSERT INTO ar.practices (name) VALUES ('Practice A')",
        f"""
        INSERT INTO ar.user_practices (user_id, practice_id)
        SELECT u.id, p.id FROM ar.users u, ar.practices p WHERE u.email = '{LEAD}'
        """,
    ):
        run_sql(statement, commit=True)
    give_role(LEAD, "claim_importer")
    with app_uses_test_database():
        yield


def test_follow_up_and_worked_dates_are_separate(monkeypatch: pytest.MonkeyPatch) -> None:
    owner = browser_for(monkeypatch, OWNER)
    practice = str(one("SELECT id FROM ar.practices WHERE name = 'Practice A'"))
    upload_and_commit(
        browser_for(monkeypatch, LEAD), browser_for(monkeypatch, APPROVER), practice, "Practice_A.csv", SHEET
    )
    claim = str(one("SELECT id FROM ar.claims WHERE patient_name = 'Worked Patient'"))
    today = business_today()
    followup = today + timedelta(days=14)

    saved = owner.patch(
        f"/api/claims/{claim}", json={"worked_date": today.isoformat(), "followup_date": followup.isoformat()}
    )
    future = owner.patch(
        f"/api/claims/{claim}", json={"worked_date": (today + timedelta(days=1)).isoformat()}
    )
    statement = owner.post("/api/reports/statement/run", json={}).json()

    assert saved.status_code == 200, saved.text
    assert saved.json()["worked_date"] == today.isoformat()
    assert saved.json()["followup_date"] == followup.isoformat()
    assert future.status_code == 400 and "future" in future.json()["detail"]
    assert one("SELECT count(*) FROM ar.audit_events WHERE after ? 'worked_date'") == 1
    [row] = statement["rows"]
    assert row["worked"] == today.isoformat() and row["followup"] == followup.isoformat()
