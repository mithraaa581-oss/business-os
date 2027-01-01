"""Application settings, read from the environment or backend/.env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str
    test_database_url: str | None = None
    environment: Literal["development", "production"] = "development"
    allowed_origins: str = "http://localhost:5173"
    render_external_url: str = ""  # set by Render: the address it gave this site
    vercel: bool = False  # set by Vercel, like the three addresses below
    vercel_project_production_url: str = ""
    vercel_branch_url: str = ""
    vercel_url: str = ""
    cron_secret: SecretStr | None = None  # lets an outside clock start due work. See api/schedule.py
    frontend_dir: Path | None = None  # the built website, when the backend serves it too
    client_ip_header: str = ""  # where the host puts the visitor's address, if it can't be forged
    session_hours: int = 12
    demo_enabled: bool = True  # "Explore demo business" on the welcome page
    demo_ai: Literal["", "yes", "no"] = ""  # may demo visitors use the AI key? Blank: in development only
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    ai_provider: Literal["", "claude", "gemini"] = ""  # blank: whichever has a key
    claude_model: str = "claude-opus-5-6"
    gemini_model: str = "gemini-3.8-flash"
    gemini_backup_model: str = "gemini-3.5-flash-lite"  # when the first is overloaded

    # Email for approved messages. Off until a server and a sender are set.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr | None = None
    email_from: str = ""
    email_test_to: str = ""  # if set, every message goes here instead of to customers and suppliers
    email_organisations: str = ""  # ids that may send. Blank: everyone in development, nobody in production

    # Problems sent by email. Off until the mailbox, its app password and the owner's address are set.
    inbox_user: str = ""
    inbox_password: SecretStr | None = None
    inbox_from: str = ""  # the owner's address, always listened to
    inbox_accounts: Literal["", "yes", "no"] = ""  # yes: also anyone with an account, about their own business
    inbox_business: Literal["", "demo"] = ""  # blank: the business of the account with that address
    inbox_imap_host: str = "imap.gmail.com"
    inbox_smtp_host: str = "smtp.gmail.com"
    # Hosts that block sending email: the address of the script in scripts/mail_relay.gs. Keep it private.
    inbox_relay_url: SecretStr | None = None
    inbox_checked_by: str = "mx.google.com"  # whose check of the sender is trusted

    @property
    def inbox_secret(self) -> str:
        """App passwords are often shown in groups, with spaces that aren't part of them."""
        return self.inbox_password.get_secret_value().replace(" ", "") if self.inbox_password else ""

    @field_validator("database_url")
    @classmethod
    def _driver(cls, url: str) -> str:
        """Hosts hand out postgres:// addresses, which don't say which driver to use."""
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url

    @model_validator(mode="after")
    def _on_vercel(self) -> "Settings":
        """What is always true there, so it can't be forgotten."""
        if self.vercel:
            self.environment = "production"
            self.client_ip_header = "x-real-ip"  # Vercel overwrites whatever a visitor sends
            if "session_hours" not in self.model_fields_set:
                self.session_hours = 30 * 24  # people stay signed in for 30 days
        return self

    def may_email(self, organisation_id: int) -> bool:
        listed = {part.strip() for part in self.email_organisations.split(",") if part.strip()}
        return str(organisation_id) in listed if listed else not self.is_production

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def demo_may_use_ai(self) -> bool:
        return self.demo_ai == "yes" or (not self.demo_ai and not self.is_production)

    @property
    def origins(self) -> set[str]:
        given = f"{self.allowed_origins},{self.render_external_url}".split(",")
        vercel = [f"https://{host}" for host in (
            self.vercel_project_production_url, self.vercel_branch_url, self.vercel_url) if host]
        return {o.strip().rstrip("/") for o in [*given, *vercel] if o.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
