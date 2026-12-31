"""Check the email settings by sending one test message to EMAIL_TEST_TO.

    python scripts/check_email.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import Settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.database.models import Organisation, User  # noqa: E402
from app.services import email_service  # noqa: E402


def main() -> None:
    settings = Settings()
    needed = {"SMTP_HOST": settings.smtp_host, "EMAIL_FROM": settings.email_from,
              "EMAIL_TEST_TO": settings.email_test_to}
    if missing := [name for name, value in needed.items() if not value]:
        sys.exit(f"Set {', '.join(missing)} in backend/.env first.")
    message = email_service.compose(
        Organisation(name="Business OS"), User(full_name="Business OS", email=settings.email_from),
        settings.email_test_to, "Your email settings work", "Business OS can send email from this mailbox.",
        settings.email_test_to)
    try:
        email_service.transmit(message)
    except AppError as exc:
        sys.exit(exc.message)
    print("Sent one test message to EMAIL_TEST_TO. Check the inbox, and the spam folder.")


if __name__ == "__main__":
    main()
