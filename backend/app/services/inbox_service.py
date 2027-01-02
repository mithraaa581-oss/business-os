"""Problems sent by email. Someone writes to a separate mailbox, the agents work on it, and the
answer goes back with its evidence.

INBOX_FROM is listened to and, if INBOX_ACCOUNTS is yes, people with an account, each about their own
business. Anyone can write about a demo, with the code its page shows, because its records are made up.
Anyone may also say on their page which address they will write from, for a day. Nobody can name an
address that belongs to someone else's account.
The mail server has to confirm who sent it. Replies go to that person and nowhere else.
If agents prepared something, the reply waits up to HOLD_FOR for a person's decision, and reports it.
"""

import hashlib
import hmac
import html
import imaplib
import json
import logging
import re
import time
import urllib.request
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr, parsedate_to_datetime

from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, func, select, text as sql
from sqlalchemy.orm import Session

from app.agents.registry import REGISTRY
from app.core.config import Settings
from app.core.errors import AppError
from app.core.permissions import AGENTS_RUN
from app.database.models import Approval, AssistantRequest, AuditLog, EmailSender, Organisation, User
from app.orchestrator import coordinator, language, solver
from app.services import ai_service, audit_service, email_service
from app.services.dashboard_service import has_records

log = logging.getLogger("business_os.inbox")

RECEIVED, REPLIED = "inbox.received", "inbox.replied"
HELD, UNSENT = "inbox.waiting", "inbox.unsent"
HOLD_FOR = timedelta(minutes=10)  # how long a reply waits for a decision on what the agents prepared
TIMEOUT_SECONDS = 20
MAX_BYTES = 200_000  # of each message. The words come first, so large attachments are never downloaded
MAX_WORDS_LENGTH = 2000  # characters, as on the page
DAILY_LIMIT = 30  # problems in 24 hours for one business, so a mail loop can't use up the AI quota
TOTAL_LIMIT = 100  # for all of them together
WAIT_AFTER_REFUSAL = 600  # seconds. Repeated wrong passwords can lock a mailbox
SUBJECT = "A problem in my business"
NAMED_FOR = timedelta(days=1)
DEMO_CODE = re.compile(r"\s*\(demo shop (\d{1,9})-([0-9a-f]{12})\)", re.IGNORECASE)
RELAY_HOST = "https://script.google.com/"
LABELS = ("Finding", "Evidence", "Problem", "Action", "Impact")

CHECK_EVERY = 15  # seconds between looks that open pages ask for
LOCK = 30_000_002  # any fixed number: one email is saved at a time, however many copies of the site look

_looked = -CHECK_EVERY  # when an open page last had the mailbox looked at
_not_ours: set[bytes] = set()  # demo codes from another copy of the site, so they aren't fetched every time
_refused: tuple[tuple[str, str], float] | None = None  # the sign-in that failed, and when


def ready(settings: Settings) -> bool:
    return bool(settings.inbox_user and settings.inbox_secret)


def plain(address: str) -> str:
    return address.strip().lower()


def listened_to(db: Session, settings: Settings) -> list[str]:
    found = {plain(settings.inbox_from)} - {""}
    if settings.inbox_accounts == "yes":
        found |= set(db.scalars(select(User.email).join(Organisation).where(
            User.is_active, Organisation.is_demo.is_(False))))
    found |= set(db.scalars(select(EmailSender.address).where(EmailSender.expires_at > datetime.now(UTC))))
    return sorted(found - {plain(settings.inbox_user)})  # or it could answer itself


def write_from(db: Session, user: User, address: str, home: User | None = None) -> None:
    """Remembers where this person will email from. The caller commits."""
    address, now = plain(address), datetime.now(UTC)
    if address == plain(Settings().inbox_user):
        raise AppError(422, "own_mailbox", "That is the address to write to. Enter your own.")
    owner = db.scalar(select(User).where(User.email == address))
    if owner and owner.id not in {user.id, home.id if home else None}:
        raise AppError(409, "has_account", "That address has its own account here. Sign in to it to email from it.")
    db.execute(sql("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK})
    db.execute(delete(EmailSender).where(EmailSender.user_id == user.id, EmailSender.address != address))
    named = db.get(EmailSender, address, populate_existing=True)
    if named and named.user_id == user.id and named.expires_at > now:
        named.expires_at = now + NAMED_FOR
        return
    if named:
        db.delete(named)
        db.flush()
    db.add(EmailSender(address=address, user_id=user.id, created_at=now, expires_at=now + NAMED_FOR))


def named_sender(db: Session, address: str) -> EmailSender | None:
    return db.scalar(select(EmailSender).where(
        EmailSender.address == address, EmailSender.expires_at > datetime.now(UTC)))


def is_older(message: EmailMessage, named: EmailSender) -> bool:
    """Whether it was written before the address was named: then it wasn't about this page."""
    try:
        return parsedate_to_datetime(str(message["Date"])) < named.created_at - timedelta(minutes=5)
    except (TypeError, ValueError):
        return False


def demo_code(settings: Settings, user: User) -> str:
    """Ties an email to one demo. It can't be guessed, and another copy of the site gives a different one."""
    seed = f"{user.id}:{user.created_at.timestamp()}:{user.email}"
    signed = hmac.new(settings.inbox_secret.encode(), seed.encode(), hashlib.sha256).hexdigest()
    return f"(demo shop {user.id}-{signed[:12]})"


def demo_asker(db: Session, settings: Settings, subject: str) -> User | None:
    code = DEMO_CODE.search(subject)
    user = db.scalar(select(User).join(Organisation).where(
        User.id == int(code[1]), User.is_active, Organisation.is_demo)) if code else None
    if not user or not hmac.compare_digest(demo_code(settings, user), code[0].strip().lower()):
        return None
    return user if AGENTS_RUN in {p.key for p in user.role.permissions} else None


def is_genuine(message: EmailMessage, settings: Settings, expected: str) -> bool:
    """Whether this is from that person. Anyone can type any From address, so the server's check decides."""
    senders = message.get_all("From", [])
    if len(senders) != 1:
        return False
    sender = parseaddr(str(senders[0]))[1].lower()
    if sender != expected or sender == plain(settings.inbox_user):
        return False
    # The newest is on top. Those below could have been written by the sender.
    checks = message.get_all("Authentication-Results", [])
    if not checks:
        return False
    server, _, results = " ".join(str(checks[0]).split()).lower().partition(";")
    domain = re.escape(sender.rsplit("@", 1)[-1])
    return server.strip() == settings.inbox_checked_by.lower() and any(
        re.match(r"\s*dmarc=pass\b", part) and re.search(rf"header\.from={domain}(\s|$)", part)
        for part in results.split(";"))


def is_new_problem(message: EmailMessage) -> bool:
    """Automatic messages could loop for ever, and a "thanks" isn't a problem to work on."""
    return str(message.get("Auto-Submitted", "no")).lower() == "no" and not message.get("In-Reply-To")


def words(message: EmailMessage) -> str:
    part = message.get_body(("plain", "html"))
    try:
        text = part.get_content() if part else ""
    except (LookupError, ValueError):  # an unknown character set
        text = ""
    if part and part.get_content_subtype() == "html":
        text = re.sub(r"(?is)<(style|script|head)\b.*?</\1>", "", text)
        text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?i)<br\s*/?>|</(p|div)>", "\n", text)))
    text = re.split(r"(?m)^-- ?\r?$", text)[0]  # the signature
    subject = email_service.one_line(str(message.get("Subject", "")))
    text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    subject = DEMO_CODE.sub("", subject)
    return "\n".join(filter(None, [subject, text])).replace("\x00", "")[:MAX_WORDS_LENGTH].strip()


def asker(db: Session, settings: Settings, sender: str) -> User | None:
    """Whose business the agents look at: the one whose page named this sender, or the sender's own, or
    for the owner the newest demo if set so."""
    if named := named_sender(db, sender):
        user = named.user
        return user if user.is_active and AGENTS_RUN in {p.key for p in user.role.permissions} else None
    people = select(User).join(Organisation).where(User.is_active)
    user = db.scalar(people.where(User.email == sender, Organisation.is_demo.is_(False)))
    if (sender == plain(settings.inbox_from) and settings.inbox_business == "demo"
            and not (user and has_records(db, user.organisation_id))):
        if not settings.is_production:  # there, demos belong to visitors
            user = db.scalar(people.where(Organisation.is_demo, User.role_key == "owner")
                             .order_by(User.id.desc()).limit(1))
    return user if user and AGENTS_RUN in {p.key for p in user.role.permissions} else None


class Emailed(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    question: str
    status: str
    created_at: datetime
    reply: str | None = None  # as in reply_state


class Address(BaseModel):
    to: str
    sender: str | None  # the address it has to come from. Empty until a demo visitor names theirs
    subject: str
    latest: Emailed | None = None  # so the page can show the agents at work on it


def latest(db: Session, user: User) -> Emailed | None:
    request_id = db.scalar(select(AuditLog.details["request_id"].as_integer()).where(
        AuditLog.organisation_id == user.organisation_id, AuditLog.action == RECEIVED,
    ).order_by(AuditLog.id.desc()).limit(1))
    request = db.scalar(select(AssistantRequest).where(
        AssistantRequest.organisation_id == user.organisation_id, AssistantRequest.id == request_id,
        AssistantRequest.user_id == user.id)) if request_id else None
    if not request:
        return None
    found = Emailed.model_validate(request)
    found.reply = reply_state(db, request)
    return found


def address_for(db: Session, user: User) -> Address | None:
    """Where this person can email a problem about the business they are looking at, if they can."""
    settings = Settings()
    if not ready(settings):
        return None
    named = db.scalar(select(EmailSender.address).where(
        EmailSender.user_id == user.id, EmailSender.expires_at > datetime.now(UTC)))
    if user.organisation.is_demo or named:
        return Address(to=plain(settings.inbox_user), sender=named, latest=latest(db, user), subject=SUBJECT)
    sender = user.email
    if sender not in listened_to(db, settings):
        return None
    found = asker(db, settings, sender)
    if not found or found.organisation_id != user.organisation_id:
        return None
    return Address(to=plain(settings.inbox_user), sender=sender, subject=SUBJECT, latest=latest(db, user))


def _accept(db: Session, user: User, message: EmailMessage, sender: str) -> int | None:
    """Saves one problem. The audit entry remembers which message to answer."""
    message_id = email_service.one_line(str(message.get("Message-ID", "")))[:500]
    db.execute(sql("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK})
    received = select(func.count()).select_from(AuditLog).where(AuditLog.action == RECEIVED)
    if message_id and db.scalar(received.where(AuditLog.details["message_id"].astext == message_id)):
        return None
    today = received.where(AuditLog.created_at > datetime.now(UTC) - timedelta(days=1))
    if (db.scalar(today) >= TOTAL_LIMIT
            or db.scalar(today.where(AuditLog.organisation_id == user.organisation_id)) >= DAILY_LIMIT):
        log.warning("the limit of emailed problems in 24 hours is reached")
        return None
    problem = words(message)
    if len(problem) < 3:
        return None
    request = AssistantRequest(
        organisation_id=user.organisation_id, user_id=user.id, question=problem, solve=True,
        plan=[], actions=[], status="running", input_tokens=0, output_tokens=0)
    db.add(request)
    db.flush()
    audit_service.record(
        db, user.organisation_id, RECEIVED, f"{user.full_name} emailed a problem to BIZIQ",
        details={"request_id": request.id, "message_id": message_id, "sender": sender,
                 "subject": DEMO_CODE.sub("", email_service.one_line(str(message.get("Subject", ""))))[:200],
                 "attachments": any(True for _ in message.iter_attachments())})
    db.commit()
    return request.id


def sign_in(settings: Settings) -> imaplib.IMAP4_SSL:
    box = imaplib.IMAP4_SSL(settings.inbox_imap_host, timeout=TIMEOUT_SECONDS)
    try:
        box.login(settings.inbox_user, settings.inbox_secret)
    except BaseException:
        box.shutdown()
        raise
    return box


def _collect(box: imaplib.IMAP4_SSL, db: Session, settings: Settings) -> list[int]:
    box.select("INBOX")
    return [request_id for sender in [*listened_to(db, settings), None]
            for request_id in _collect_from(box, db, settings, sender)]


def _collect_from(box: imaplib.IMAP4_SSL, db: Session, settings: Settings, sender: str | None) -> list[int]:
    """From one address or, without one, everything about a demo."""
    since = (datetime.now(UTC) - timedelta(days=1)).date()
    month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[since.month - 1]
    wanted = ("FROM", re.sub(r'["\\\s]', "", sender)) if sender else ("SUBJECT", "demo shop")
    _, found = box.uid("SEARCH", "UNSEEN", "SINCE", f"{since.day}-{month}-{since.year}", wanted[0], f'"{wanted[1]}"')
    accepted = []
    for uid in (found[0] or b"").split():
        if uid in _not_ours:
            continue
        _, parts = box.uid("FETCH", uid, f"(BODY.PEEK[]<0.{MAX_BYTES}>)")
        raw = next((part[1] for part in parts if isinstance(part, tuple)), None)
        if raw is None:
            continue
        message = message_from_bytes(raw, policy=policy.default)
        subject = email_service.one_line(str(message.get("Subject", "")))
        about_demo = bool(DEMO_CODE.search(subject))
        if about_demo != (sender is None):
            continue
        writer = sender or parseaddr(str(message.get("From", "")))[1].lower()
        if about_demo and not demo_asker(db, settings, subject):
            _not_ours.add(uid)  # stays unread, for the copy of the site it belongs to
            continue
        if sender and (named := named_sender(db, sender)) and is_older(message, named):
            continue
        if not is_genuine(message, settings, writer):
            log.warning("ignored an email whose sender couldn't be confirmed")
        elif is_new_problem(message):
            user = demo_asker(db, settings, subject) if about_demo else asker(db, settings, writer)
            if not user:
                log.warning("no business to look at. Open the demo, or check INBOX_BUSINESS and INBOX_FROM")
                continue  # stays unread, so it is picked up once there is one
            if request_id := _accept(db, user, message, writer):
                accepted.append(request_id)
        box.uid("STORE", uid, "+FLAGS", r"(\Seen)")
    return accepted


def claim_new(db: Session) -> list[int]:
    """Problems that have arrived since the last look, and those whose reply has waited long enough."""
    settings = Settings()  # read afresh, so a change to backend/.env works without a restart
    return [*_new_mail(db, settings), *overdue(db)] if ready(settings) else []


def _new_mail(db: Session, settings: Settings) -> list[int]:
    global _refused
    login = (settings.inbox_user, settings.inbox_secret)
    if _refused and _refused[0] == login and time.monotonic() - _refused[1] < WAIT_AFTER_REFUSAL:
        return []
    try:
        box = sign_in(settings)
    except imaplib.IMAP4.error:
        _refused = (login, time.monotonic())
        log.warning("the mailbox refused the sign-in. Check INBOX_USER and INBOX_PASSWORD in backend/.env")
        return []
    except OSError as exc:
        log.warning("the mailbox couldn't be reached: %s", type(exc).__name__)
        return []
    _refused = None
    try:
        return _collect(box, db, settings)
    finally:
        try:
            box.logout()
        except (OSError, imaplib.IMAP4.error):
            pass


def sections(db: Session, request: AssistantRequest, attachments: bool) -> list[tuple[str, list[str]]]:
    """The reply as headings and lines, for both the plain and the designed version."""
    found: list[tuple[str, list[str]]] = [("You wrote", request.question.splitlines())]
    if request.status != "completed":
        found.append(("Not finished", [request.error or "This couldn't be finished.",
                                       "Nothing was changed. Please send your problem again."]))
    else:
        for line in filter(None, map(str.strip, request.answer.splitlines())):
            label = re.match(rf"({'|'.join(LABELS)}):\s*(.*)", line)
            if label:
                found.append((label[1], [label[2]] if label[2] else []))
            else:
                found[-1][1].append(line) if len(found) > 1 else found.append(("Answer", [line]))
        # The model sometimes lists the facts straight after the finding, without the Evidence label.
        if not any(title == "Evidence" for title, _ in found):
            for at, (title, lines) in enumerate(found):
                facts = [line for line in lines if line.startswith("- ")]
                if title == "Finding" and 0 < len(facts) < len(lines):
                    found[at:at + 1] = [(title, [line for line in lines if line not in facts]), ("Evidence", facts)]
                    break
    checked = [f"- {REGISTRY[task.agent_key].info.name}: {task.result['summary']}"
               for task in coordinator.tasks_of(db, request) if task.result and not task.parent_id]
    if checked:
        found.append(("What the agents checked in your records", list(dict.fromkeys(checked))))
    decisions = _decisions(db, request)
    waiting = [a for a in request.actions if decisions.get(a["approval_id"]) == "pending"]
    words_for = {"approved": "Approved, ready for you to send", "done": "Approved and done", "rejected": "Rejected"}
    decided = [f"- {words_for[status]}: {a['title']}" for a in request.actions
               if (status := decisions.get(a["approval_id"])) in words_for]
    if decided:
        found.append(("What you decided", decided))
    if waiting:
        found.append(("Waiting for your approval", [f"- {a['title']}. {a['reason']}" for a in waiting]
                      + ["Nothing goes to a customer or supplier until you approve it."]))
    if attachments:
        found.append(("Your attachment", ["Attachments aren't read. Use Add a photo on the Overview page."]))
    # Headings follow the language the person wrote in, or was answered in.
    spoken = language.of(request.answer or "", language.of(request.question))
    return [(language.heading(title, spoken), lines) for title, lines in found if lines]


def compose(settings: Settings, user: User, parts: list[tuple[str, list[str]]],
            subject: str, message_id: str, sender: str) -> EmailMessage:
    organisation = user.organisation
    site = settings.allowed_origins.split(",")[0].strip().rstrip("/")
    if settings.vercel and settings.vercel_project_production_url:
        site = f"https://{settings.vercel_project_production_url}"
    # Links to this computer look like spam to mail filters, and don't open on a phone.
    link = f"{site}/approvals" if site.startswith("https://") else None
    decide = "To decide, open Business OS and choose Approvals."
    footer = (f"From the agents of {organisation.name}"
              + (", a demo business with made-up records" if organisation.is_demo else "")
              + ". Replies aren't read. For a new problem, send a new email.")
    message = EmailMessage()
    message["From"] = formataddr(("Business OS", settings.inbox_user))
    message["To"] = sender  # the person who wrote, whose address was confirmed. Never anyone else
    message["Subject"] = f"Re: {email_service.one_line(subject) or 'Your problem'}"
    message["Message-ID"] = make_msgid(domain=settings.inbox_user.rsplit("@", 1)[-1])
    message["Auto-Submitted"] = "auto-replied"
    if re.fullmatch(r"<[^<>\s]+>", message_id):
        message["In-Reply-To"] = message["References"] = message_id
    message.set_content("\n\n".join(
        [f"{title.upper()}\n" + "\n".join(lines) for title, lines in parts]
        + [f"Open Approvals: {link}" if link else decide, footer]))
    blocks = "".join(
        f'<h2 style="font:600 14px Arial,sans-serif;color:#172B46;margin:22px 0 6px">{html.escape(title)}</h2>'
        + "".join(f'<p style="margin:0 0 6px">{html.escape(line)}</p>' for line in lines)
        for title, lines in parts)
    message.add_alternative(
        '<div style="background:#F7F5EF;padding:24px"><div style="max-width:600px;margin:auto;background:#fff;'
        'border:1px solid #E6E2D9;border-radius:10px;padding:24px;font:15px/1.5 Arial,sans-serif;color:#334155">'
        '<div style="font:600 22px Georgia,serif;color:#172B46">Business OS</div>'
        + blocks + (f'<p style="margin:26px 0"><a href="{html.escape(link)}" style="background:#172B46;color:#fff;'
                    'padding:11px 18px;border-radius:6px;text-decoration:none">Open Approvals</a></p>' if link
                    else f'<p style="margin:26px 0">{decide}</p>') +
        f'<p style="font-size:12px;color:#64748B">{html.escape(footer)}</p></div></div>', subtype="html")
    return message


def _relay(url: str, message: EmailMessage) -> None:
    """Sends over HTTPS, through a script that belongs to the same mailbox."""
    if not url.startswith(RELAY_HOST):
        raise AppError(502, "email_failed", f"INBOX_RELAY_URL must start with {RELAY_HOST}")
    data = json.dumps({"to": message["To"], "subject": message["Subject"],
                       "text": message.get_body(("plain",)).get_content(),
                       "html": message.get_body(("html",)).get_content()}).encode()
    request = urllib.request.Request(url, data, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS * 2) as answer:
            sent = json.loads(answer.read(10_000)).get("sent") is True
    except (OSError, ValueError, AttributeError) as exc:  # never the address, which is private
        log.warning("the mail script couldn't be used: %s", type(exc).__name__)
        sent = False
    if not sent:
        raise AppError(502, "email_failed", "The mail script didn't send the reply. Check INBOX_RELAY_URL.")


def reply(settings: Settings, message: EmailMessage) -> None:
    if settings.inbox_relay_url and (url := settings.inbox_relay_url.get_secret_value().strip()):
        _relay(url, message)
    else:
        email_service.transmit(message, email_service.Mailbox(
            settings.inbox_smtp_host, 587, settings.inbox_user, settings.inbox_secret))


def handle(open_session: Callable[[], AbstractContextManager[Session]], request_id: int) -> None:
    """Has the agents work on one emailed problem, then answers the email."""
    with open_session() as db:
        request = db.get(AssistantRequest, request_id)
        fresh = request.status == "running"  # otherwise the agents are done, and only the reply is left
        connection = ai_service.status_for(db.get(User, request.user_id).organisation)
        if fresh and not connection.can_solve:
            request.status, request.error = "failed", connection.message[:300]
            request.finished_at = datetime.now(UTC)
            db.commit()
    if fresh and connection.can_solve:
        coordinator.handle(open_session, request_id, solver.answer)
    finish(open_session, request_id, now=not fresh)


def finish(open_session: Callable[[], AbstractContextManager[Session]], request_id: int, now: bool = False) -> None:
    """Answers the email once, when everything the agents prepared is decided, or now if asked to."""
    with open_session() as db:
        # Locked, so two decisions at the same moment can't send two replies.
        request = db.scalar(select(AssistantRequest).where(AssistantRequest.id == request_id).with_for_update())
        events = _events(db, request) if request else {}
        if RECEIVED not in events or events.keys() & {REPLIED, UNSENT} or request.status == "running":
            db.rollback()
            return
        received, user = events[RECEIVED], db.get(User, request.user_id)
        about = {"request_id": request_id}
        if not now and "pending" in _decisions(db, request).values():
            if HELD not in events:
                audit_service.record(db, request.organisation_id, HELD,
                                     f"The reply to {user.full_name} waits for a decision", details=about)
            db.commit()
            return
        settings = Settings()
        try:
            reply(settings, compose(settings, user, sections(db, request, received["attachments"]),
                                    received["subject"], received["message_id"], received["sender"]))
        except Exception:  # not tried again, because it may have gone out after all
            audit_service.record(db, request.organisation_id, UNSENT,
                                 f"The reply to {user.full_name} couldn't be sent", details=about)
            db.commit()
            raise
        audit_service.record(
            db, request.organisation_id, REPLIED, f"BIZIQ answered {user.full_name} by email",
            agent_name="BIZIQ", details=about)
        db.commit()


def _events(db: Session, request: AssistantRequest) -> dict[str, dict]:
    """What has happened with the email behind this request. Empty if it wasn't emailed."""
    return dict(db.execute(select(AuditLog.action, AuditLog.details).where(
        AuditLog.organisation_id == request.organisation_id,
        AuditLog.action.in_((RECEIVED, HELD, REPLIED, UNSENT)),
        AuditLog.details["request_id"].as_integer() == request.id)).all())


def _decisions(db: Session, request: AssistantRequest) -> dict[int, str]:
    return dict(db.execute(select(Approval.id, Approval.status).where(
        Approval.organisation_id == request.organisation_id,
        Approval.id.in_([action["approval_id"] for action in request.actions]))).all())


def reply_state(db: Session, request: AssistantRequest) -> str | None:
    """Where the reply is: working, waiting (for a decision), sent or failed. None if it wasn't emailed."""
    events = _events(db, request)
    if RECEIVED not in events:
        return None
    return next((state for action, state in ((REPLIED, "sent"), (UNSENT, "failed"), (HELD, "waiting"))
                 if action in events), "working")


def about(db: Session, approval: Approval) -> list[int]:
    """The problems this item was prepared for."""
    return list(db.scalars(select(AssistantRequest.id).where(
        AssistantRequest.organisation_id == approval.organisation_id,
        AssistantRequest.actions.contains([{"approval_id": approval.id}]))))


def overdue(db: Session) -> list[int]:
    """Problems whose reply has waited long enough for a decision. It then says what still waits."""
    now, request_id = datetime.now(UTC), AuditLog.details["request_id"].as_integer()
    settled = select(request_id).where(AuditLog.action.in_((REPLIED, UNSENT)),
                                       AuditLog.created_at > now - timedelta(days=2))
    return list(db.scalars(select(request_id).where(
        AuditLog.action == HELD, AuditLog.created_at > now - timedelta(days=1),
        AuditLog.created_at <= now - HOLD_FOR, request_id.not_in(settled),
        request_id.in_(select(AssistantRequest.id)))))


def is_refused(settings: Settings) -> bool:
    """Whether the mail server turned down the password in use now."""
    return bool(_refused and _refused[0] == (settings.inbox_user, settings.inbox_secret))


def look_now(open_session: Callable[[], AbstractContextManager[Session]]) -> None:
    """For hosts where nothing runs between visits: an open page asks for this. Ends when all is answered."""
    global _looked
    if time.monotonic() - _looked < CHECK_EVERY:
        return
    _looked = time.monotonic()
    with open_session() as db:
        found = claim_new(db)
    for request_id in found:
        try:
            handle(open_session, request_id)
        except Exception:
            log.exception("an emailed problem could not be answered")  # the others still are
