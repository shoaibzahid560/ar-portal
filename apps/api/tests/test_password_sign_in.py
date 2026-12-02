"""Email and password sign-in: temporary passwords from an administrator, the forced change, and lockout."""

import asyncio
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.passwords import hash_password, problem_with, verify_password
from app.main import app
from tests.auth_helpers import app_uses_test_database, browser_for
from tests.db import migrate_fresh, requires_database, run_sql, sessionmaker

OWNER, ADMIN, WORKER = "owner@example.com", "admin@example.com", "worker@example.com"
TEMPORARY = "Temporary-Pass-2026"


def test_passwords_are_hashed_and_checked() -> None:
    stored = hash_password("correct horse battery")

    assert stored.startswith("scrypt$") and "correct" not in stored
    assert verify_password("correct horse battery", stored)
    assert not verify_password("correct horse batterY", stored)
    assert not verify_password("anything", None)  # accounts without a password never match
    assert not verify_password("x" * 500, stored)


@pytest.mark.parametrize(
    ("password", "problem"),
    [
        ("short", "at least 10"),
        ("worker@example.com", "email"),
        ("Worker-2026-x", "email"),
        ("1234567890", "too easy"),
        ("aaaaaaaaaaaa", "too easy"),
    ],
)
def test_password_rules(password: str, problem: str) -> None:
    assert problem in (problem_with(password, WORKER) or "")


def test_a_good_password_passes_the_rules() -> None:
    assert problem_with("Blue-Ridge-Clinic-42", WORKER) is None


def one(sql: str) -> object:
    [(value,)] = run_sql(sql)
    return value


@pytest.fixture(scope="module")
def database() -> Iterator[None]:
    migrate_fresh()
    run_sql(
        f"""
        INSERT INTO ar.users (email, full_name, role_id)
        SELECT v.email, v.name, r.id
        FROM (VALUES ('{OWNER}', 'Owner', 'system_admin'),
                     ('{ADMIN}', 'Admin', 'org_admin')) AS v(email, name, role_key)
        JOIN ar.roles r ON r.key = v.role_key
        """,
        commit=True,
    )
    with app_uses_test_database():
        yield


@pytest.fixture
def google_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "google_sign_in", False)


def login(email: str, password: str) -> tuple[TestClient, dict]:
    browser = TestClient(app, follow_redirects=False)
    response = browser.post("/api/auth/password/login", json={"email": email, "password": password})
    return browser, {"status_code": response.status_code, **response.json()}


@requires_database
def test_temporary_password_must_be_changed_before_anything_else(
    database: None, monkeypatch: pytest.MonkeyPatch, google_off: None
) -> None:
    admin = browser_for_admin(monkeypatch)
    role = "ar_associate"
    created = admin.post(
        "/api/users",
        json={"email": WORKER, "full_name": "Worker", "role_key": role, "password": TEMPORARY},
    )
    assert created.status_code == 201, created.text
    assert created.json()["has_password"] and created.json()["password_must_change"]
    assert "Temporary" not in str(run_sql("SELECT after FROM ar.audit_events WHERE action = 'user.created'"))

    browser, result = login(" Worker@Example.com ", TEMPORARY)
    assert result == {"status_code": 200, "must_change_password": True}
    me = browser.get("/api/auth/me").json()
    assert me["user"]["password_must_change"] is True
    blocked = browser.get("/api/claims")
    assert blocked.status_code == 403 and "temporary" in blocked.json()["detail"]

    wrong_current = browser.post(
        "/api/auth/password/change",
        json={"current_password": "not-the-one-1", "new_password": "Blue-Ridge-Clinic-42"},
    )
    too_short = browser.post(
        "/api/auth/password/change", json={"current_password": TEMPORARY, "new_password": "short"}
    )
    same = browser.post(
        "/api/auth/password/change", json={"current_password": TEMPORARY, "new_password": TEMPORARY}
    )
    changed = browser.post(
        "/api/auth/password/change",
        json={"current_password": TEMPORARY, "new_password": "Blue-Ridge-Clinic-42"},
    )

    assert wrong_current.status_code == 400 and "current password" in wrong_current.json()["detail"]
    assert too_short.status_code == 400 and "at least 10" in too_short.json()["detail"]
    assert same.status_code == 400
    assert changed.status_code == 204
    assert browser.get("/api/claims").status_code == 200  # the same session carries on
    assert login(WORKER, TEMPORARY)[1]["status_code"] == 401  # the temporary one no longer works
    assert login(WORKER, "Blue-Ridge-Clinic-42")[1]["must_change_password"] is False


@requires_database
def test_wrong_passwords_get_one_message_and_five_lock_the_account(
    database: None, monkeypatch: pytest.MonkeyPatch, google_off: None
) -> None:
    unknown = login("nobody@example.com", "Whatever-2026-x")[1]
    wrong = login(WORKER, "Wrong-Password-1")[1]
    assert unknown == wrong == {"status_code": 401, "detail": "The email or password is incorrect."}

    for _ in range(4):
        login(WORKER, "Wrong-Password-1")
    locked = login(WORKER, "Blue-Ridge-Clinic-42")[1]  # even the right password, while locked

    assert locked["status_code"] == 401 and "Try again in 15 minutes" in locked["detail"]
    assert one(f"SELECT locked_until IS NOT NULL FROM ar.users WHERE email = '{WORKER}'") is True
    assert one("SELECT count(*) FROM ar.notifications WHERE kind = 'auth.locked'") >= 1  # type: ignore[operator]

    # An administrator's reset unlocks the account and signs the person out everywhere.
    admin = browser_for_admin(monkeypatch)
    worker_id = one(f"SELECT id FROM ar.users WHERE email = '{WORKER}'")
    users = {u["email"]: u for u in admin.get("/api/users").json()}
    assert users[WORKER]["locked"] is True
    reset = admin.post(f"/api/users/{worker_id}/password", json={"password": "Fresh-Start-2026"})
    assert reset.status_code == 200 and reset.json()["locked"] is False
    assert login(WORKER, "Fresh-Start-2026")[1] == {"status_code": 200, "must_change_password": True}


@requires_database
def test_inactive_accounts_and_people_without_a_password_cannot_sign_in(
    database: None, monkeypatch: pytest.MonkeyPatch, google_off: None
) -> None:
    assert login(OWNER, "No-Password-Yet-1")[1]["status_code"] == 401  # created before passwords
    run_sql(f"UPDATE ar.users SET status = 'paused' WHERE email = '{WORKER}'", commit=True)
    paused = login(WORKER, "Fresh-Start-2026")[1]
    run_sql(f"UPDATE ar.users SET status = 'active' WHERE email = '{WORKER}'", commit=True)
    assert paused == {"status_code": 401, "detail": "The email or password is incorrect."}


@requires_database
def test_google_sign_in_is_off_unless_switched_on(
    database: None, monkeypatch: pytest.MonkeyPatch, google_off: None
) -> None:
    browser = TestClient(app, follow_redirects=False)

    assert browser.get("/api/auth/options").json() == {"google": False}
    assert browser.get("/api/auth/google/login").headers["location"] == "/login?error=google_off"
    assert browser.get("/api/auth/google/callback").headers["location"] == "/login?error=google_off"


@requires_database
def test_the_command_line_sets_the_owners_password(
    database: None, monkeypatch: pytest.MonkeyPatch, google_off: None
) -> None:
    from app import cli

    monkeypatch.setattr(cli, "get_sessionmaker", sessionmaker)
    set_user_password = cli.set_user_password

    with pytest.raises(SystemExit, match="at least 10"):
        asyncio.run(set_user_password(OWNER, "short"))
    message = asyncio.run(set_user_password(OWNER.upper(), "Harbor-Lights-2026"))

    assert "Password set" in message
    assert login(OWNER, "Harbor-Lights-2026")[1] == {"status_code": 200, "must_change_password": False}


def browser_for_admin(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """The admin signs in through the simulated Google answer, which needs Google switched on."""
    monkeypatch.setattr(get_settings(), "google_sign_in", True)
    browser = browser_for(monkeypatch, ADMIN)
    monkeypatch.setattr(get_settings(), "google_sign_in", False)
    return browser
