import pytest
from sqlalchemy import select, update

from app.database.models import AuditLog, DevicePin, Organisation, User
from tests.test_auth import ACCOUNT

URL = "/api/auth/pins"


@pytest.fixture
def owner(client):
    client.post("/api/auth/register", json=ACCOUNT)
    return client


def set_pin(client, pin="483920"):
    return client.post(URL, json={"pin": pin, "device": "Laptop"})


def enter(client, pin="483920"):
    return client.post(f"{URL}/sign-in", json={"pin": pin})


def test_the_owner_sets_a_pin_and_opens_their_organisation_with_it(owner, db):
    made = set_pin(owner)
    assert made.status_code == 201
    cookie = made.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    owner.post("/api/auth/logout")
    assert owner.get("/api/auth/me").status_code == 401
    assert owner.get(f"{URL}/here").json() == {"name": "Ada Owner"}
    assert enter(owner).json()["organisation"]["name"] == "Acme"
    assert owner.get("/api/auth/me").json()["email"] == "ada@example.com"
    stored = db.scalar(select(DevicePin))
    assert "483920" not in stored.pin_hash and owner.cookies["business_os_device"] != stored.token_hash


def test_five_wrong_tries_remove_the_pin_even_with_the_right_one_after(owner, db):
    set_pin(owner)
    owner.post("/api/auth/logout")
    assert "4 tries left" in enter(owner, "000001").json()["error"]["message"]
    for _ in range(3):
        assert enter(owner, "000001").status_code == 401
    assert "removed" in enter(owner, "000001").json()["error"]["message"]
    assert enter(owner).status_code == 401 and owner.get(f"{URL}/here").json() == {"name": None}
    assert db.scalars(select(AuditLog.action)).all().count("auth.login_failed") == 5


def test_a_right_pin_starts_the_count_again(owner):
    set_pin(owner)
    for _ in range(2):
        for _ in range(4):
            enter(owner, "000001")
        assert enter(owner).status_code == 200


def test_a_pin_is_worth_nothing_in_another_browser(owner):
    set_pin(owner)
    owner.cookies.clear()
    assert enter(owner).status_code == 401
    owner.cookies.set("business_os_device", "guessed")
    assert enter(owner).status_code == 401


@pytest.mark.parametrize("pin", ["111111", "123456", "654321", "890123", "12345", "1234567", "abcdef", "٤٨٣٩٢٠"])
def test_easy_or_wrong_pins_are_refused(owner, pin):
    assert set_pin(owner, pin).status_code == 422


def test_removing_replacing_and_closed_accounts(owner, db):
    first = set_pin(owner).json()["id"]
    second = set_pin(owner, "709134").json()["id"]
    assert [p["id"] for p in owner.get(URL).json()] == [second]
    assert enter(owner).status_code == 401 and enter(owner, "709134").status_code == 200
    db.execute(update(User).values(is_active=False))
    db.expire_all()
    assert enter(owner, "709134").status_code == 401
    db.execute(update(User).values(is_active=True))
    db.expire_all()
    assert owner.delete(f"{URL}/{first}").status_code == 404
    assert owner.delete(f"{URL}/{second}").status_code == 204
    assert enter(owner, "709134").status_code == 401


def test_others_cannot_see_or_remove_it_and_the_demo_has_none(owner, db):
    mine = set_pin(owner).json()["id"]
    owner.post("/api/auth/register", json=ACCOUNT | {"email": "other@example.com"})
    assert owner.get(URL).json() == [] and owner.delete(f"{URL}/{mine}").status_code == 404
    db.execute(update(Organisation).values(is_demo=True))
    db.expire_all()
    assert set_pin(owner).status_code == 403
