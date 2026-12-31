"""Tests run on real PostgreSQL, because tenant isolation and audit rules live there."""

from datetime import date

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIR, get_settings
from app.core.security import login_throttle
from app.database.connection import get_db
from app.database.models import Organisation
from app.main import app

TODAY = date(2026, 3, 16)


@pytest.fixture(scope="session")
def engine():
    url = get_settings().test_database_url
    if not url or not (make_url(url).database or "").endswith("_test"):
        pytest.exit("Set TEST_DATABASE_URL to a database whose name ends in _test.")
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    config = Config(BACKEND_DIR / "alembic.ini")
    config.attributes["url"] = url
    command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    """A session whose work, commits included, is rolled back after the test."""
    with engine.connect() as conn:
        outer = conn.begin()
        with Session(
            conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        ) as session:
            yield session
        outer.rollback()


@pytest.fixture
def client(db):
    login_throttle.clear()
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def org(db):
    organisation = Organisation(name="Test Org", currency="USD", timezone="UTC")
    db.add(organisation)
    db.flush()
    return organisation


@pytest.fixture
def add(db, org):
    def _add(model, **fields):
        row = model(**{"organisation_id": org.id, **fields})
        db.add(row)
        db.flush()
        return row

    return _add
