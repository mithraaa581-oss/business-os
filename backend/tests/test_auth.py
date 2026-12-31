from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.security import hash_password
from app.database.models import AuditLog, User, UserSession

ACCOUNT = {
    "organisation_name": "Acme", "currency": "EUR", "timezone": "Europe/Paris",
    "full_name": "Ada Owner", "email": "Ada@example.com", "password": "correct-horse-battery",
}
CREDENTIALS = {"email": "ada@example.com", "password": ACCOUNT["password"]}


def test_register_signs_in_as_owner(client, db):
    response = client.post("/api/auth/register", json=ACCOUNT)
    assert response.status_code == 201
    assert "httponly" in response.headers["set-cookie"].lower()
    me = client.get("/api/auth/me").json()
    assert me["email"] == "ada@example.com"
    assert me["role"] == "Owner"
    assert me["organisation"]["currency"] == "EUR"
    stored = db.scalar(select(User.password_hash))
    assert stored.startswith("$argon2id$")


def test_new_organisation_dashboard_is_empty_not_invented(client):
    client.post("/api/auth/register", json=ACCOUNT)
    body = client.get("/api/dashboard").json()
    assert body["has_records"] is False
    assert body["health"]["score"] is None
    assert body["alerts"] == []


def test_register_rejects_duplicates_and_bad_input(client):
    client.post("/api/auth/register", json=ACCOUNT)
    duplicate = client.post("/api/auth/register", json=ACCOUNT)
    assert duplicate.status_code == 409
    assert "email" in duplicate.json()["error"]["fields"]
    bad = client.post(
        "/api/auth/register",
        json=ACCOUNT | {"password": "short", "timezone": "Mars/Base", "currency": "euro"},
    )
    assert bad.status_code == 422
    assert set(bad.json()["error"]["fields"]) == {"password", "timezone", "currency"}


def test_logout_revokes_the_session_on_the_server(client):
    client.post("/api/auth/register", json=ACCOUNT)
    token = client.cookies["business_os_session"]
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set("business_os_session", token)
    assert client.get("/api/auth/me").status_code == 401


def test_expired_session_and_inactive_user_are_refused(client, db):
    client.post("/api/auth/register", json=ACCOUNT)
    db.execute(update(User).values(is_active=False))
    assert client.get("/api/auth/me").status_code == 401
    db.execute(update(User).values(is_active=True))
    assert client.get("/api/auth/me").status_code == 200
    db.execute(update(UserSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    assert client.get("/api/auth/me").status_code == 401


def test_failed_sign_ins_are_audited_then_throttled(client, db):
    client.post("/api/auth/register", json=ACCOUNT)
    wrong = CREDENTIALS | {"password": "wrong"}
    for _ in range(5):
        assert client.post("/api/auth/login", json=wrong).status_code == 401
    assert client.post("/api/auth/login", json=CREDENTIALS).status_code == 429
    actions = db.scalars(select(AuditLog.action)).all()
    assert actions.count("auth.login_failed") == 5


def test_unknown_email_looks_the_same_as_a_wrong_password(client):
    client.post("/api/auth/register", json=ACCOUNT)
    wrong = client.post("/api/auth/login", json=CREDENTIALS | {"password": "wrong"})
    unknown = client.post("/api/auth/login", json=CREDENTIALS | {"email": "x@example.com"})
    assert (wrong.status_code, wrong.json()) == (unknown.status_code, unknown.json())


def test_requests_from_other_sites_are_refused(client):
    evil = client.post("/api/auth/login", json=CREDENTIALS, headers={"Origin": "https://evil.test"})
    assert evil.status_code == 403
    allowed = next(iter(get_settings().origins))
    own = client.post("/api/auth/login", json=CREDENTIALS, headers={"Origin": allowed})
    assert own.status_code == 401


def test_protected_routes_need_a_session(client):
    for path in ("/api/dashboard", "/api/agents", "/api/activity"):
        assert client.get(path).status_code == 401


def test_staff_cannot_see_money_or_audit_history(client, add):
    add(
        User, email="staff@example.com", full_name="Sam Staff", role_key="staff",
        password_hash=hash_password("staff-password"),
    )
    client.post(
        "/api/auth/login", json={"email": "staff@example.com", "password": "staff-password"}
    )
    body = client.get("/api/dashboard").json()
    assert body["finance"] is None
    assert "collections" not in {part["key"] for part in body["health"]["parts"]}
    assert all(fact["format"] != "money" for fact in body["briefing"])
    assert client.get("/api/activity").status_code == 403
