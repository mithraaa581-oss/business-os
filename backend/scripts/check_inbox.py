"""Check the mailbox that receives problems: signs in to read and to send. Sends nothing.

    python scripts/check_inbox.py
"""

import imaplib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import Settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.services import email_service, inbox_service  # noqa: E402


def main() -> None:
    settings = Settings()
    needed = {"INBOX_USER": settings.inbox_user, "INBOX_PASSWORD": settings.inbox_secret,
              "INBOX_FROM": settings.inbox_from}
    if missing := [name for name, value in needed.items() if not value]:
        sys.exit(f"Set {', '.join(missing)} in backend/.env first.")
    if settings.inbox_user.strip().lower() == settings.inbox_from.strip().lower():
        sys.exit("INBOX_FROM must be a different address from INBOX_USER.")
    try:
        inbox_service.sign_in(settings).logout()
        email_service._connect(email_service.Mailbox(
            settings.inbox_smtp_host, 587, settings.inbox_user, settings.inbox_secret)).quit()
    except (imaplib.IMAP4.error, email_service.smtplib.SMTPAuthenticationError):
        sys.exit("The mailbox refused the sign-in. Check INBOX_USER and INBOX_PASSWORD in backend/.env. "
                 "Gmail needs an app password, not the normal one.")
    except (OSError, AppError) as exc:
        sys.exit(f"The mailbox couldn't be reached ({type(exc).__name__}). Check the internet connection.")
    print("The mailbox works. Start the backend, then email a problem from the INBOX_FROM address.")


if __name__ == "__main__":
    main()
