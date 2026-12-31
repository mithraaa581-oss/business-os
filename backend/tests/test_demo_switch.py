"""Looking at the demo while signed in, and going back to your own business."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from app.api.authentication import demo_throttle
from app.core.security import hash_token
from app.database.models import UserSession
from tests.test_auth import ACCOUNT

HOME, SESSION = "business_os_home", "business_os_session"


@pytest.fixture
def owner(client):
    demo_throttle.clear()
    client.post("/api/auth/register", json=ACCOUNT)
    return client


def test_a_signed_in_person_can_visit_the_demo_and_come_back(owner):
    assert owner.get("/api/auth/me").json()["home"] is None
    visit = owner.post("/api/auth/demo")
    assert visit.json()["organisation"]["is_demo"] and visit.json()["home"] == "Acme"
    assert visit.headers.get_list("set-cookie")[-1].lower().count("httponly") == 1
    assert owner.get("/api/auth/me").json()["home"] == "Acme"
    assert len(owner.get("/api/approvals").json()) == 4
    demo_token = owner.cookies[SESSION]
    back = owner.post("/api/auth/demo/leave")
    assert back.status_code == 200 and back.json()["organisation"]["name"] == "Acme"
    assert owner.get("/api/auth/me").json()["email"] == "ada@example.com"
    assert owner.get("/api/approvals").json() == [] and HOME not in owner.cookies
    owner.cookies.set(SESSION, demo_token)  # the visit is over on the server too
    assert owner.get("/api/auth/me").status_code == 401


def test_opening_the_demo_twice_still_leads_home(owner):
    owner.post("/api/auth/demo")
    assert owner.post("/api/auth/demo").json()["home"] == "Acme"
    assert owner.post("/api/auth/demo/leave").json()["organisation"]["name"] == "Acme"


def test_there_is_no_way_back_without_a_live_session_of_your_own(owner, db):
    assert owner.post("/api/auth/demo/leave").status_code == 409  # not in the demo
    owner.post("/api/auth/demo")
    db.execute(update(UserSession).where(UserSession.token_hash == hash_token(owner.cookies[HOME]))
               .values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    assert owner.get("/api/auth/me").json()["home"] is None
    assert owner.post("/api/auth/demo/leave").status_code == 409
    owner.cookies.clear()
    owner.post("/api/auth/demo")
    demo_token = owner.cookies[SESSION]
    for bad in ("made-up", demo_token):
        owner.cookies.set(HOME, bad)
        assert owner.post("/api/auth/demo/leave").status_code == 409


def test_signing_out_of_the_demo_signs_out_of_both(owner, db):
    own = owner.cookies[SESSION]
    owner.post("/api/auth/demo")
    assert owner.post("/api/auth/logout").status_code == 204
    assert db.scalar(select(func.count(UserSession.token_hash))) == 0
    owner.cookies.set(SESSION, own)
    assert owner.get("/api/auth/me").status_code == 401


def test_signing_in_as_someone_else_forgets_the_way_back(owner):
    owner.post("/api/auth/demo")
    other = ACCOUNT | {"email": "bo@example.com", "organisation_name": "Bolt"}
    assert owner.post("/api/auth/register", json=other).json()["home"] is None
    assert HOME not in owner.cookies
