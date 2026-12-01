"""Full sign-in, session and permission behaviour against a real database (Google is simulated)."""

import asyncio
from collections.abc import Iterator

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from app import cli
from app.core.config import get_settings
from app.core.context import Ctx, require
from app.main import app
from tests.auth_helpers import app_uses_test_database, sign_in_as
from tests.db import migrate_fresh, requires_database, run_sql, sessionmaker

pytestmark = requires_database

ADMIN = "admin@example.com"
ASSOCIATE = "associate@example.com"
PAUSED = "paused@example.com"


@pytest.fixture(scope="module", autouse=True)
def database() -> Iterator[None]:
    migrate_fresh()
    run_sql(
        f"""
        INSERT INTO ar.users (email, full_name, role_id, status)
        SELECT v.email, v.name, r.id, v.status
        FROM (VALUES ('{ADMIN}', 'Admin Person', 'system_admin', 'active'),
                     ('{ASSOCIATE}', 'Associate Person', 'ar_associate', 'active'),
                     ('{PAUSED}', 'Paused Person', 'ar_associate', 'paused'))
             AS v(email, name, role_key, status)
        JOIN ar.roles r ON r.key = v.role_key
        """,
        commit=True,
    )
    with app_uses_test_database():
        yield


def audit_count(action: str, entity_id: str) -> int:
    [(count,)] = run_sql(
        f"SELECT count(*) FROM ar.audit_events WHERE action = '{action}' AND entity_id = '{entity_id}'"
    )
    return count


def test_registered_active_user_gets_a_session(monkeypatch: pytest.MonkeyPatch) -> None:
    browser, location = sign_in_as(monkeypatch, ADMIN)

    assert location == "/dashboard"
    me = browser.get("/api/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert body["user"]["email"] == ADMIN
    assert body["role"]["key"] == "system_admin"
    assert "users.manage" in body["permissions"]


def test_session_token_is_stored_only_as_a_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    browser, _ = sign_in_as(monkeypatch, ADMIN)
    token = browser.cookies["ar_session"]

    assert run_sql(f"SELECT count(*) FROM ar.sessions WHERE token_hash = '{token}'") == [(0,)]


def test_each_sign_in_writes_exactly_one_audit_event(monkeypatch: pytest.MonkeyPatch) -> None:
    [(user_id,)] = run_sql(f"SELECT id::text FROM ar.users WHERE email = '{ASSOCIATE}'")
    before = audit_count("auth.login", user_id)

    sign_in_as(monkeypatch, ASSOCIATE)

    assert audit_count("auth.login", user_id) == before + 1


def test_unregistered_person_is_refused_and_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    browser, location = sign_in_as(monkeypatch, "stranger@example.com")

    assert location == "/login?error=not_registered"
    assert "ar_session" not in browser.cookies
    assert audit_count("auth.login_denied", "stranger@example.com") == 1


def test_paused_user_gets_the_same_answer_as_an_unknown_one(monkeypatch: pytest.MonkeyPatch) -> None:
    _, location = sign_in_as(monkeypatch, PAUSED)

    assert location == "/login?error=not_registered"


@pytest.mark.parametrize(("domain", "verified"), [("gmail.com", True), (None, True), ("example.com", False)])
def test_wrong_domain_or_unverified_email_is_refused(
    monkeypatch: pytest.MonkeyPatch, domain: str | None, verified: bool
) -> None:
    _, location = sign_in_as(monkeypatch, ADMIN, domain=domain, verified=verified)

    assert location == "/login?error=domain"


def test_signed_out_session_stops_working(monkeypatch: pytest.MonkeyPatch) -> None:
    browser, _ = sign_in_as(monkeypatch, ADMIN)
    token = browser.cookies["ar_session"]

    assert browser.post("/api/auth/logout").status_code == 204

    stolen = TestClient(app, cookies={"ar_session": token})
    assert stolen.get("/api/auth/me").status_code == 401


def _idle(minutes: int) -> None:
    run_sql(
        f"UPDATE ar.sessions SET last_seen_at = now() - interval '{minutes} minutes' "
        "WHERE id = (SELECT id FROM ar.sessions ORDER BY created_at DESC LIMIT 1)",
        commit=True,
    )


def test_idle_session_expires_after_a_working_day(monkeypatch: pytest.MonkeyPatch) -> None:
    browser, _ = sign_in_as(monkeypatch, ASSOCIATE)

    _idle(31)
    still_signed_in = browser.get("/api/auth/me").status_code
    _idle(8 * 60 + 1)
    signed_out = browser.get("/api/auth/me").status_code

    assert still_signed_in == 200
    assert signed_out == 401


def test_hipaa_mode_signs_out_after_30_minutes_idle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "hipaa_mode", True)
    browser, _ = sign_in_as(monkeypatch, ASSOCIATE)

    _idle(31)

    assert browser.get("/api/auth/me").status_code == 401


def test_deactivated_user_is_locked_out_on_the_next_request(monkeypatch: pytest.MonkeyPatch) -> None:
    run_sql(
        "INSERT INTO ar.users (email, full_name, role_id) "
        "SELECT 'temp@example.com', 'Temp', id FROM ar.roles WHERE key = 'ar_associate' "
        "ON CONFLICT (email) DO NOTHING",
        commit=True,
    )
    browser, _ = sign_in_as(monkeypatch, "temp@example.com")
    assert browser.get("/api/auth/me").status_code == 200

    run_sql("UPDATE ar.users SET status = 'deactivated' WHERE email = 'temp@example.com'", commit=True)

    assert browser.get("/api/auth/me").status_code == 401


def test_no_cookie_means_401() -> None:
    assert TestClient(app).get("/api/auth/me").status_code == 401


def test_require_gives_403_without_the_permission(monkeypatch: pytest.MonkeyPatch) -> None:
    @app.get("/api/_test/users-manage")
    async def protected(ctx: Ctx = Depends(require("users.manage"))) -> dict:  # noqa: B008
        return {"ok": True}

    try:
        associate, _ = sign_in_as(monkeypatch, ASSOCIATE)
        admin, _ = sign_in_as(monkeypatch, ADMIN)
        assert associate.get("/api/_test/users-manage").status_code == 403
        assert admin.get("/api/_test/users-manage").status_code == 200
    finally:
        app.router.routes.pop()


def test_create_admin_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "get_sessionmaker", sessionmaker)

    first = asyncio.run(cli.create_admin("New.Admin@Example.com", "New Admin"))
    again = asyncio.run(cli.create_admin("new.admin@example.com", "New Admin"))

    assert first == "Created System Administrator new.admin@example.com."
    assert "Nothing changed" in again
    rows = run_sql(
        "SELECT r.key, u.status FROM ar.users u JOIN ar.roles r ON r.id = u.role_id "
        "WHERE u.email = 'new.admin@example.com'"
    )
    assert rows == [("system_admin", "active")]
    assert run_sql("SELECT count(*) FROM ar.audit_events WHERE request_id = 'cli:create-admin'") == [(1,)]
