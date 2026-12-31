"""Running online: one program serves the website and the API."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import website
from app.core.config import Settings


@pytest.fixture
def site(tmp_path):
    (tmp_path / "secret.txt").write_text("private")
    root = tmp_path / "web"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("the app")
    (root / "assets" / "a1.js").write_text("code")
    app = FastAPI()
    app.get("/api/health")(lambda: {"status": "ok"})
    website.install(app, root)
    return TestClient(app)


def test_pages_files_and_the_api_share_one_address(site):
    assert site.get("/api/health").json() == {"status": "ok"}
    for page in ("/", "/approvals", "/agents/finance"):
        assert site.get(page).text == "the app"
    assert "immutable" in site.get("/assets/a1.js").headers["cache-control"]
    assert site.head("/").status_code == 200


@pytest.mark.parametrize("path", ["/api/nothing", "/api", "/assets/old.js"])
def test_missing_things_are_not_the_app(site, path):
    assert site.get(path).status_code == 404


@pytest.mark.parametrize("path", ["/%2e%2e/secret.txt", "/..%2fsecret.txt", "/assets/%2e%2e/%2e%2e/secret.txt"])
def test_files_outside_the_website_stay_private(site, path):
    assert "private" not in site.get(path).text


def test_a_hosts_settings_are_understood():
    settings = Settings(database_url="postgres://u:p@h/d", render_external_url="https://x.onrender.com",
                        allowed_origins="")
    assert settings.database_url == "postgresql+psycopg://u:p@h/d"
    assert settings.origins == {"https://x.onrender.com"}
