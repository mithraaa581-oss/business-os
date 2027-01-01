"""Fingerprint sign-in, with a pretend device that signs as a real one does."""

import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select, update
from webauthn.helpers import bytes_to_base64url as b64

from app.core.config import get_settings
from app.database.models import AuditLog, Organisation, Passkey, PasskeyChallenge, User
from tests.test_auth import ACCOUNT

ORIGIN = sorted(get_settings().origins)[0]
HOST = ORIGIN.split("//")[1].split(":")[0]
URL = "/api/auth/passkeys"


class Device:
    def __init__(self):
        self.key, self.id, self.count = ec.generate_private_key(ec.SECP256R1()), secrets.token_bytes(16), 0

    def _data(self, flags, host):
        self.count += 1
        return hashlib.sha256(host.encode()).digest() + bytes([flags]) + self.count.to_bytes(4, "big")

    def _said(self, kind, options, origin):
        return json.dumps({"type": kind, "challenge": options["challenge"], "origin": origin}).encode()

    def _credential(self, **response):
        return {"id": b64(self.id), "rawId": b64(self.id), "type": "public-key",
                "response": {name: b64(value) for name, value in response.items()}}

    def register(self, options, origin=ORIGIN, flags=0x45):
        point = self.key.public_key().public_numbers()
        public = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: point.x.to_bytes(32, "big"), -3: point.y.to_bytes(32, "big")})
        data = self._data(flags, HOST) + bytes(16) + len(self.id).to_bytes(2, "big") + self.id + public
        return self._credential(clientDataJSON=self._said("webauthn.create", options, origin),
                                attestationObject=cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": data}))

    def sign(self, options, origin=ORIGIN, flags=0x05):
        data, said = self._data(flags, HOST), self._said("webauthn.get", options, origin)
        signature = self.key.sign(data + hashlib.sha256(said).digest(), ec.ECDSA(hashes.SHA256()))
        return self._credential(clientDataJSON=said, authenticatorData=data, signature=signature)


@pytest.fixture
def site(client):
    from app.api.passkeys import passkey_throttle

    passkey_throttle.clear()
    client.headers["Origin"] = ORIGIN
    client.post("/api/auth/register", json=ACCOUNT)
    return client


def add(site, device, **how):
    options = site.post(f"{URL}/new/options").json()
    return site.post(f"{URL}/new", json={"credential": device.register(options, **how), "device": "Phone"})


def sign_in(site, device, **how):
    options = site.post(f"{URL}/sign-in/options", json={}).json()
    return site.post(f"{URL}/sign-in", json={"credential": device.sign(options, **how)})


def test_the_owner_sets_up_a_fingerprint_and_opens_their_organisation_with_it(site, db):
    device = Device()
    assert add(site, device).status_code == 201
    site.post("/api/auth/logout")
    assert site.get("/api/auth/me").status_code == 401
    assert sign_in(site, device).json()["organisation"]["name"] == "Acme"
    me = site.get("/api/auth/me").json()
    assert (me["email"], me["role"]) == ("ada@example.com", "Owner")
    assert site.get(URL).json()[0]["last_used_at"]
    assert "auth.passkey_added" in db.scalars(select(AuditLog.action)).all()


def test_an_answer_works_once_and_only_for_a_while(site, db):
    device = Device()
    add(site, device)
    proof = {"credential": device.sign(site.post(f"{URL}/sign-in/options", json={}).json())}
    assert site.post(f"{URL}/sign-in", json=proof).status_code == 200
    assert site.post(f"{URL}/sign-in", json=proof).status_code == 400
    late = device.sign(site.post(f"{URL}/sign-in/options", json={}).json())
    db.execute(update(PasskeyChallenge).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    assert site.post(f"{URL}/sign-in", json={"credential": late}).status_code == 400
    invented = device.sign({"challenge": b64(secrets.token_bytes(32))})
    assert site.post(f"{URL}/sign-in", json={"credential": invented}).status_code == 400


def test_a_finger_must_be_checked_on_this_site(site):
    device = Device()
    assert add(site, device, origin="https://evil.test").status_code == 400
    assert add(site, device, flags=0x41).status_code == 400  # touched, but nobody's finger was checked
    assert add(site, device).status_code == 201
    assert sign_in(site, device, origin="https://evil.test").status_code == 401
    assert sign_in(site, device, flags=0x01).status_code == 401
    assert sign_in(site, device).status_code == 200


def test_another_device_cannot_pretend(site):
    device, thief = Device(), Device()
    add(site, device)
    assert sign_in(site, thief).status_code == 401
    thief.id = device.id  # knows the name of the key, but doesn't hold it
    thief.count = 50
    assert sign_in(site, thief).status_code == 401


def test_a_removed_device_or_closed_account_cannot_sign_in(site, db):
    device = Device()
    key = add(site, device).json()["id"]
    db.execute(update(User).values(is_active=False))
    db.expire_all()
    assert sign_in(site, device).status_code == 401
    db.execute(update(User).values(is_active=True))
    db.expire_all()
    assert site.delete(f"{URL}/{key}").status_code == 204
    assert sign_in(site, device).status_code == 401


def test_people_cannot_reach_each_others_devices(site):
    first = Device()
    key = add(site, first).json()["id"]
    unused = site.post(f"{URL}/new/options").json()
    site.post("/api/auth/register", json=ACCOUNT | {"email": "other@example.com", "organisation_name": "Other"})
    assert site.get(URL).json() == []
    assert site.delete(f"{URL}/{key}").status_code == 404
    stolen = site.post(f"{URL}/new", json={"credential": Device().register(unused), "device": "x"})
    assert stolen.status_code == 400  # that number was given to someone else
    assert add(site, first).status_code == 409
    assert sign_in(site, first).json()["organisation"]["name"] == "Acme"


def test_nonsense_is_refused_and_the_demo_has_no_fingerprints(site, db):
    for credential in ({}, {"response": {}}, {"response": {"clientDataJSON": "!"}}, {"response": None}):
        assert site.post(f"{URL}/sign-in", json={"credential": credential}).status_code == 400
    db.execute(update(Organisation).values(is_demo=True))
    db.expire_all()
    assert site.post(f"{URL}/new/options").status_code == 403
    assert db.scalar(select(Passkey.id)) is None


def test_the_browser_is_asked_only_for_the_devices_it_remembers(site):
    ids = [b64(b"one of mine"), b64(b"never seen here")]
    asked = site.post(f"{URL}/sign-in/options", json={"devices": ids}).json()["allowCredentials"]
    assert [(c["id"], c["transports"]) for c in asked] == [(i, ["internal"]) for i in ids]
    assert site.post(f"{URL}/sign-in/options", json={"devices": ["a"] * 11}).status_code == 422
    made = site.post(f"{URL}/new/options").json()["authenticatorSelection"]
    assert (made["residentKey"], made["userVerification"]) == ("discouraged", "required")
