from fastapi import BackgroundTasks
from pydantic import SecretStr

from app import background, scheduler
from app.core.config import BACKEND_DIR, Settings, get_settings
from app.main import settings as app_settings


def on_vercel(monkeypatch, **more):
    for name, value in {"VERCEL": "1", **more}.items():
        monkeypatch.setenv(name, value)
    return Settings(_env_file=None, database_url="postgresql://x/y")


def test_vercel_settings_are_safe_without_being_set(monkeypatch):
    found = on_vercel(monkeypatch, VERCEL_PROJECT_PRODUCTION_URL="shop.vercel.app")
    assert found.is_production and found.client_ip_header == "x-real-ip"
    assert "https://shop.vercel.app" in found.origins
    assert found.session_hours == 720
    assert on_vercel(monkeypatch, SESSION_HOURS="12").session_hours == 12


def test_work_finishes_before_the_answer_on_vercel(monkeypatch):
    done, later = [], BackgroundTasks()
    background.start(later, done.append, 1)
    assert done == [] and len(later.tasks) == 1
    monkeypatch.setattr(get_settings(), "vercel", True)
    background.start(later, done.append, 2)
    background.start(later, lambda: 1 / 0)  # a failure doesn't lose the answer
    assert done == [2] and len(later.tasks) == 1


def test_only_the_clock_can_start_due_work(client, monkeypatch):
    checks = []
    monkeypatch.setattr(scheduler, "check_once", lambda: checks.append(1))
    monkeypatch.setattr(get_settings(), "cron_secret", None)
    for sent in ("", "Bearer ", "Bearer None"):
        assert client.post("/api/schedule/check", headers={"Authorization": sent}).status_code == 401
    monkeypatch.setattr(get_settings(), "cron_secret", SecretStr("a-long-secret"))
    assert client.post("/api/schedule/check", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert checks == []
    assert client.post("/api/schedule/check", headers={"Authorization": "Bearer a-long-secret"}).status_code == 204
    assert checks == [1]


def test_vercel_installs_the_same_packages():
    """Vercel reads the list at the top of the repository, and can't follow a link to the other one."""
    ours = BACKEND_DIR / "requirements.txt"
    assert (BACKEND_DIR.parent / "requirements.txt").read_text().split() == ours.read_text().split()


def test_every_vercel_address_of_the_site_works_but_no_other_site(client, monkeypatch):
    def status(origin):
        return client.post("/api/auth/login", json={"email": "x@example.com", "password": "wrong"},
                           headers={"Host": "shop-team.vercel.app", "Origin": origin}).status_code

    assert status("https://shop-team.vercel.app") == 403  # elsewhere, only the listed addresses
    monkeypatch.setattr(app_settings, "vercel", True)
    assert status("https://shop-team.vercel.app") == 401
    assert status("https://evil.test") == status("http://shop-team.vercel.app") == status("null") == 403
