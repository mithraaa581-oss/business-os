import pytest
from sqlalchemy import func, select, update

from app.api import files
from app.database.models import FilePart, Organisation, StoredFile
from tests.test_auth import ACCOUNT


@pytest.fixture
def owner(client):
    client.post("/api/auth/register", json=ACCOUNT)
    return client


def upload(client, data, name="Lease.pdf"):
    started = client.post("/api/files", json={"name": name, "size": len(data)}).json()
    step = started["part_bytes"]
    for n in range(started["parts"]):
        sent = client.put(f"/api/files/{started['id']}/parts/{n}", content=data[n * step:(n + 1) * step])
        assert sent.status_code == 204
    return started


def test_a_file_comes_back_exactly_as_it_was_sent(owner):
    data = bytes(range(256)) * 30_000  # three parts
    started = upload(owner, data)
    assert started["parts"] == 3
    assert owner.get("/api/files").json()["files"] == []  # not until it is whole
    assert owner.post(f"/api/files/{started['id']}/finish").status_code == 200
    listed = owner.get("/api/files").json()
    assert [(f["name"], f["size"]) for f in listed["files"]] == [("Lease.pdf", len(data))]
    parts = [owner.get(f"/api/files/{started['id']}/parts/{n}") for n in range(3)]
    assert b"".join(p.content for p in parts) == data
    assert parts[0].headers["content-type"] == "application/octet-stream"


def test_thirty_mb_is_the_limit(owner):
    assert owner.post("/api/files", json={"name": "a", "size": files.MAX_BYTES}).status_code == 201
    assert owner.post("/api/files", json={"name": "a", "size": files.MAX_BYTES + 1}).status_code == 413


def test_parts_must_be_the_size_that_was_promised(owner):
    file_id = owner.post("/api/files", json={"name": "a", "size": 4}).json()["id"]
    for content in (b"abc", b"abcde"):
        assert owner.put(f"/api/files/{file_id}/parts/0", content=content).status_code == 422
    assert owner.put(f"/api/files/{file_id}/parts/1", content=b"abcd").status_code == 422
    assert owner.post(f"/api/files/{file_id}/finish").status_code == 409


def test_space_is_limited(owner, monkeypatch):
    monkeypatch.setattr(files, "ORGANISATION_BYTES", 10)
    assert owner.post("/api/files", json={"name": "a", "size": 6}).status_code == 201
    assert owner.post("/api/files", json={"name": "b", "size": 6}).status_code == 409
    monkeypatch.setattr(files, "SITE_BYTES", 8)
    assert owner.post("/api/files", json={"name": "b", "size": 4}).status_code == 507


def test_other_businesses_cannot_reach_a_file(owner):
    started = upload(owner, b"private")
    owner.post(f"/api/files/{started['id']}/finish")
    owner.post("/api/auth/register", json=ACCOUNT | {"email": "other@example.com"})
    assert owner.get("/api/files").json()["files"] == []
    assert owner.get(f"/api/files/{started['id']}/parts/0").status_code == 404
    assert owner.delete(f"/api/files/{started['id']}").status_code == 404


def test_deleting_a_file_removes_its_contents(owner, db):
    started = upload(owner, b"gone")
    owner.post(f"/api/files/{started['id']}/finish")
    assert owner.delete(f"/api/files/{started['id']}").status_code == 204
    assert db.scalar(select(func.count()).select_from(FilePart)) == 0
    assert db.scalar(select(func.count()).select_from(StoredFile)) == 0


def test_the_demo_keeps_no_files_and_visitors_must_sign_in(client, db):
    assert client.get("/api/files").status_code == 401
    client.post("/api/auth/register", json=ACCOUNT)
    db.execute(update(Organisation).values(is_demo=True))
    db.expire_all()
    assert client.post("/api/files", json={"name": "a", "size": 1}).status_code == 403
