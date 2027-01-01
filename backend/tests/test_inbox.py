"""Problems sent by email: who is listened to, what the agents do, and who gets the answer."""

import imaplib
import io
import json
from contextlib import nullcontext
from datetime import timedelta
from email import message_from_bytes, policy

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.errors import AppError
from app.database.models import Approval, AssistantRequest, AuditLog, User
from app.services import email_service, inbox_service
from tests.test_assistant import ai, claude, gemini, sign_in, use_settings  # noqa: F401  (fixtures)
from tests.test_solver import REASON, STOCK, first_id, send

OWNER, BOX = "me@gmail.com", "shop@gmail.com"
PASSED = "mx.google.com; dkim=pass header.i=@gmail.com; spf=pass; dmarc=pass (p=NONE) header.from=gmail.com"


def raw(sender=OWNER, checked=PASSED, body="We are running out of coffee.", subject="Coffee", **headers):
    lines = [f"Authentication-Results: {checked}"] if checked else []
    lines += [f"From: Me <{sender}>", f"To: {BOX}", f"Subject: {subject}", "Message-ID: <one@gmail.com>"]
    lines += [f"{name.replace('_', '-')}: {value}" for name, value in headers.items()]
    return "\r\n".join([*lines, "", body]).encode()


class Server:
    """Stands in for the mail server."""

    error = imaplib.IMAP4.error

    def __init__(self):
        self.mail, self.read, self.sign_ins, self.refuse = [], set(), 0, False
        self.careless = False  # finds every message, whoever it is from

    def __call__(self, *_args, **_kwargs):
        return self

    def login(self, *_):
        self.sign_ins += 1
        if self.refuse:
            raise imaplib.IMAP4.error("no")

    def uid(self, command, *args):
        if command == "SEARCH":
            wanted = args[-1].strip('"').encode()
            return "OK", [b" ".join(b"%d" % i for i, mail in enumerate(self.mail) if i not in self.read
                                    and (self.careless or wanted in mail))]
        if command == "FETCH":
            assert "PEEK" in args[1]
            return "OK", [(b"1", self.mail[int(args[0])]), b")"]
        self.read.add(int(args[0]))
        return "OK", [None]

    def select(self, _):
        pass

    logout = shutdown = lambda self: None


@pytest.fixture
def server(monkeypatch):
    box = Server()
    values = {"inbox_user": BOX, "inbox_password": "ab cd", "inbox_from": OWNER, "inbox_business": "demo", "inbox_accounts": "",
              "inbox_relay_url": "",
              "environment": "development", "allowed_origins": "http://localhost:5173"}
    box.values = values
    monkeypatch.setattr(inbox_service, "Settings", lambda: Settings(**values))
    monkeypatch.setattr(inbox_service.imaplib, "IMAP4_SSL", box)
    monkeypatch.setattr(inbox_service, "_refused", None)
    monkeypatch.setattr(inbox_service, "_not_ours", set())
    return box


@pytest.fixture
def replies(monkeypatch):
    sent = []
    monkeypatch.setattr(email_service, "transmit", lambda message, box=None: sent.append((message, box)))
    return sent


def parsed(data):
    return message_from_bytes(data, policy=policy.default)


def test_an_emailed_problem_is_worked_on_and_answered(ai, sign_in, db, server, replies, monkeypatch):  # noqa: F811
    sign_in("owner")
    server.mail.append(raw())
    [request_id] = inbox_service.claim_new(db)
    assert db.get(AssistantRequest, request_id).question == "Coffee\nWe are running out of coffee."
    task = first_id(db)
    ai.tools(STOCK)
    ai.tools(send(task))
    ai.text("Finding: Beans are <low>.\nEvidence:\n- 4 kg left\nAction: Approve the order.")
    inbox_service.handle(lambda: nullcontext(db), request_id)
    assert not replies and inbox_service.claim_new(db) == []  # the reply waits for the decision
    monkeypatch.setattr(inbox_service, "HOLD_FOR", timedelta(0))
    assert inbox_service.claim_new(db) == [request_id]  # but not for ever
    inbox_service.handle(lambda: nullcontext(db), request_id)
    [(message, box)] = replies
    assert (message["To"], message["In-Reply-To"], message["Subject"]) == (OWNER, "<one@gmail.com>", "Re: Coffee")
    assert (box.user, box.password, message["Auto-Submitted"]) == (BOX, "abcd", "auto-replied")
    text = message.get_body("plain").get_content()
    for expected in ("4 kg left", "Inventory & Supplier:", REASON, "WAITING FOR YOUR APPROVAL"):
        assert expected in text
    assert "localhost" not in str(message)
    server.values["allowed_origins"] = "https://shop.test"
    user = db.get(User, db.get(AssistantRequest, request_id).user_id)
    online = inbox_service.compose(inbox_service.Settings(), user, [("A", ["b"])], "x", "", OWNER)
    assert all("https://shop.test/approvals" in online.get_body(kind).get_content() for kind in ("plain", "html"))
    assert "&lt;low&gt;" in message.get_body("html").get_content()
    server.values |= {"vercel": True, "vercel_project_production_url": "mine.vercel.app"}
    online = inbox_service.compose(inbox_service.Settings(), user, [("A", ["b"])], "x", "", OWNER)
    assert "https://mine.vercel.app/approvals" in online.get_body("plain").get_content()
    assert db.scalar(select(Approval.status).where(Approval.reason == REASON) if hasattr(Approval, "reason")
                     else select(Approval.status).order_by(Approval.id.desc()).limit(1)) == "pending"
    assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.action == inbox_service.REPLIED)) == 1
    assert inbox_service.claim_new(db) == []


def test_evidence_gets_its_heading_when_the_model_forgets_it(sign_in, db, server):  # noqa: F811
    sign_in("owner")
    server.mail.append(raw())
    request = db.get(AssistantRequest, inbox_service.claim_new(db)[0])
    request.status, request.answer = "completed", "Finding: Billed twice.\n- Bill A\n- Bill B\nAction: Ask."
    db.commit()
    assert inbox_service.sections(db, request, False)[1:4] == [
        ("Finding", ["Billed twice."]), ("Evidence", ["- Bill A", "- Bill B"]), ("Action", ["Ask."])]


def test_a_problem_is_never_worked_on_twice(sign_in, db, server):  # noqa: F811
    sign_in("owner")
    server.mail += [raw(), raw()]
    assert len(inbox_service.claim_new(db)) == 1


@pytest.mark.parametrize("data", [
    raw(sender="stranger@gmail.com"), raw(sender=BOX), raw(checked=""),
    raw(checked="mx.google.com; spf=fail; dmarc=fail header.from=gmail.com"),
    raw(checked="evil.com; dmarc=pass header.from=gmail.com"),
    raw(checked="mx.google.com; dmarc=pass header.from=gmail.com.evil.com"),
    raw(checked="mx.google.com; dmarc=fail header.from=gmail.com", Authentication_Results=PASSED),
    raw(From="other@gmail.com"), raw(Auto_Submitted="auto-replied"), raw(In_Reply_To="<x@gmail.com>"),
])
def test_forged_other_and_automatic_mail_is_ignored(sign_in, db, server, data):  # noqa: F811
    server.careless = True
    sign_in("owner")
    server.mail.append(data)
    assert inbox_service.claim_new(db) == [] and server.read == {0}
    assert not db.scalar(select(func.count(AssistantRequest.id)))


def test_a_failure_is_answered_too(sign_in, db, server, replies, monkeypatch):  # noqa: F811
    sign_in("owner")
    use_settings(monkeypatch)  # no AI key
    server.mail.append(raw())
    [request_id] = inbox_service.claim_new(db)
    inbox_service.handle(lambda: nullcontext(db), request_id)
    assert "NOT FINISHED" in replies[0][0].get_body("plain").get_content()


def test_a_refused_sign_in_is_not_repeated_until_it_changes(db, server):
    server.refuse = True
    inbox_service.claim_new(db)
    inbox_service.claim_new(db)
    assert server.sign_ins == 1
    server.values["inbox_password"] = "new"
    inbox_service.claim_new(db)
    assert server.sign_ins == 2


def test_it_is_off_until_set_up_and_demos_stay_private_in_production(sign_in, db, server):  # noqa: F811
    sign_in("owner")
    server.values["environment"] = "production"
    assert inbox_service.asker(db, inbox_service.Settings(), OWNER) is None
    server.values["inbox_password"] = ""
    assert inbox_service.claim_new(db) == [] and server.sign_ins == 0


def test_the_senders_own_account_is_used_by_default(sign_in, db, server):  # noqa: F811
    sign_in("owner")
    user = db.scalar(select(User).where(User.role_key == "owner").limit(1))
    user.organisation.is_demo = False
    db.commit()
    assert inbox_service.asker(db, inbox_service.Settings(), user.email).id == user.id


def test_people_with_an_account_are_answered_about_their_own_business(
        sign_in, db, server, replies, monkeypatch):  # noqa: F811
    client = sign_in("owner")
    user = db.scalar(select(User).where(User.role_key == "owner").limit(1))
    user.organisation.is_demo, user.email = False, "client@gmail.com"
    db.commit()
    assert client.get("/api/assistant/email").json() is None
    server.mail.append(raw(sender="client@gmail.com"))
    assert inbox_service.claim_new(db) == [] and not server.read  # never even fetched
    server.values["inbox_accounts"] = "yes"
    assert client.get("/api/assistant/email").json() == {
        "to": BOX, "sender": "client@gmail.com", "subject": inbox_service.SUBJECT, "latest": None}
    [request_id] = inbox_service.claim_new(db)
    assert db.get(AssistantRequest, request_id).organisation_id == user.organisation_id
    shown = client.get("/api/assistant/email").json()["latest"]
    assert (shown["id"], shown["status"]) == (request_id, "running")
    use_settings(monkeypatch)
    inbox_service.handle(lambda: nullcontext(db), request_id)
    assert replies[0][0]["To"] == "client@gmail.com"
    user.is_active = False
    db.commit()
    server.mail.append(raw(sender="client@gmail.com", X_Other="1"))
    assert inbox_service.claim_new(db) == [] and server.read == {0}


STRANGER = "judge@gmail.com"


def test_anyone_can_email_about_the_demo_they_are_looking_at(
        sign_in, db, server, replies, monkeypatch):  # noqa: F811
    client = sign_in("owner")
    server.values |= {"environment": "production", "inbox_from": ""}
    shown = client.get("/api/assistant/email").json()
    assert shown["to"] == BOX and shown["sender"] is None
    server.mail.append(raw(sender=STRANGER, subject=shown["subject"]))
    assert inbox_service.claim_new(db) == []  # nobody has said this address is theirs
    assert client.put("/api/assistant/email", json={"address": "Judge@gmail.com"}).json()["sender"] == STRANGER
    [request_id] = inbox_service.claim_new(db)
    request = db.get(AssistantRequest, request_id)
    assert request.question == f"{inbox_service.SUBJECT}\nWe are running out of coffee."
    use_settings(monkeypatch)
    inbox_service.handle(lambda: nullcontext(db), request_id)
    assert replies[0][0]["To"] == STRANGER and "demo shop" not in replies[0][0]["Subject"]
    assert inbox_service.claim_new(db) == []


@pytest.mark.parametrize("change", ["code", "forged", "real", "switched off"])
def test_a_demo_code_only_opens_its_own_demo(sign_in, db, server, change):  # noqa: F811
    client = sign_in("owner")
    client.get("/api/assistant/email")
    user = db.scalar(select(User).where(User.role_key == "owner").limit(1))
    subject, checked = f"Help {inbox_service.demo_code(inbox_service.Settings(), user)}", PASSED
    if change == "code":
        subject = subject[:-2] + ("0" if subject[-2] != "0" else "1") + ")"
    elif change == "forged":
        checked = "mx.google.com; dmarc=fail header.from=gmail.com"
    elif change == "real":
        user.organisation.is_demo = False
    else:
        user.is_active = False
    db.commit()
    # Even from the owner, whose other emails are about the newest demo.
    server.mail += [raw(sender=STRANGER, checked=checked, subject=subject), raw(checked=checked, subject=subject)]
    assert inbox_service.claim_new(db) == []
    assert server.read == ({0, 1} if change == "forged" else set())  # the rest may be another site's
    assert not db.scalar(select(func.count(AssistantRequest.id)))


def test_replies_can_go_through_the_mail_script(sign_in, db, server, replies, monkeypatch):  # noqa: F811
    sign_in("owner")
    user, posted, answers = db.scalar(select(User).limit(1)), [], [b'{"sent": true}', b"<html>Error</html>"]
    monkeypatch.setattr(inbox_service.urllib.request, "urlopen", lambda request, timeout: (
        posted.append((request.full_url, json.loads(request.data))), io.BytesIO(answers.pop(0)))[1])
    message = inbox_service.compose(inbox_service.Settings(), user, [("A", ["b"])], "Tea", "", STRANGER)
    server.values["inbox_relay_url"] = "https://script.google.com/macros/s/x/exec"
    inbox_service.reply(inbox_service.Settings(), message)
    [(url, mail)] = posted
    assert url.endswith("/x/exec") and (mail["to"], mail["subject"]) == (STRANGER, "Re: Tea")
    assert "A\nb" in mail["text"] and "<h2" in mail["html"] and not replies
    with pytest.raises(AppError):
        inbox_service.reply(inbox_service.Settings(), message)
    server.values["inbox_relay_url"] = "https://evil.test/"
    with pytest.raises(AppError):
        inbox_service.reply(inbox_service.Settings(), message)
    assert len(posted) == 2


def test_words_come_from_html_and_leave_the_signature(server):
    html = b"Subject: Late\r\nContent-Type: text/html\r\n\r\n<style>x{}</style><p>Van &amp; stock</p>late<br>\r\n"
    assert inbox_service.words(parsed(html)) == "Late\nVan & stock\nlate"
    assert inbox_service.words(parsed(raw(body="Help\r\n-- \r\nMe"))) == "Coffee\nHelp"


def test_an_open_page_has_emails_answered_where_nothing_else_runs(ai, sign_in, client, db, server, replies, monkeypatch):  # noqa: F811
    from app.api.assistant import session_opener
    from app.core.config import get_settings
    from app.main import app

    app.dependency_overrides[session_opener] = lambda: lambda: nullcontext(db)
    user = sign_in("owner")
    monkeypatch.setattr(inbox_service, "_looked", -inbox_service.CHECK_EVERY)
    monkeypatch.setattr(inbox_service, "address_for", lambda *_: object())
    server.mail.append(raw())
    assert client.post("/api/assistant/email/check").json() == {"refused": False}
    assert server.sign_ins == 0  # elsewhere the server looks by itself
    monkeypatch.setattr(get_settings(), "vercel", True)
    ai.text("Finding: Beans are low.")
    assert client.post("/api/assistant/email/check").json() == {"refused": False}
    assert len(replies) == 1 and server.sign_ins == 1
    client.post("/api/assistant/email/check")
    assert server.sign_ins == 1  # not again so soon


def test_the_page_is_told_when_the_mail_password_is_wrong(db, server):
    server.refuse = True
    settings = inbox_service.Settings()
    assert inbox_service.claim_new(db) == [] and inbox_service.is_refused(settings)
    server.values["inbox_password"] = "corrected"
    assert not inbox_service.is_refused(inbox_service.Settings())


def test_naming_an_address(sign_in, client, db, server):  # noqa: F811
    sign_in("owner")
    server.values["environment"] = "production"
    url, user = "/api/assistant/email", db.scalar(select(User).where(User.role_key == "owner").limit(1))
    server.mail += [raw(sender=STRANGER, Date="Thu, 01 Jan 2026 10:00:00 +0000"),
                    raw(sender=STRANGER, checked="mx.google.com; dmarc=fail header.from=gmail.com", X_Other="1")]
    assert client.put(url, json={"address": STRANGER}).status_code == 200
    assert inbox_service.claim_new(db) == [] and server.read == {1}  # too old, and not really from them
    manager = db.scalar(select(User).where(User.role_key == "manager").limit(1))
    assert client.put(url, json={"address": manager.email}).status_code == 409  # someone else's account
    assert client.put(url, json={"address": BOX}).status_code == 422
    assert client.put(url, json={"address": "nonsense"}).status_code == 422
    inbox_service.write_from(db, manager, STRANGER)  # the newest page to name it gets it
    db.commit()
    assert inbox_service.asker(db, inbox_service.Settings(), STRANGER).id == manager.id
    assert client.get(url).json()["sender"] is None
    assert client.put(url, json={"address": STRANGER}).json()["sender"] == STRANGER
    assert inbox_service.asker(db, inbox_service.Settings(), STRANGER).id == user.id


@pytest.mark.parametrize("how", ["approve", "reject", "now", "broken"])
def test_the_reply_goes_out_after_the_decision(ai, sign_in, db, server, replies, monkeypatch, how):  # noqa: F811
    from app.api.assistant import session_opener
    from app.main import app

    app.dependency_overrides[session_opener] = lambda: lambda: nullcontext(db)
    client = sign_in("owner")
    server.mail.append(raw())
    [request_id] = inbox_service.claim_new(db)
    url = f"/api/assistant/requests/{request_id}"
    assert client.get(url).json()["reply"] == "working"
    task = first_id(db)
    ai.tools(STOCK)
    ai.tools(send(task))
    ai.text("Finding: Beans are low.")
    inbox_service.handle(lambda: nullcontext(db), request_id)
    found = client.get(url).json()
    [action] = found["actions"]
    assert found["reply"] == "waiting" and action["can_decide"] and action["body"] and not replies
    if how == "broken":
        def fail(*_):
            raise AppError(502, "email_failed", "no")
        monkeypatch.setattr(email_service, "transmit", fail)
        assert client.post(f"{url}/reply").status_code == 502
        assert client.get(url).json()["reply"] == "failed"
        monkeypatch.setattr(inbox_service, "HOLD_FOR", timedelta(0))
        assert inbox_service.claim_new(db) == []  # it may have gone out, so it isn't sent again
        return
    if how == "now":
        assert client.post(f"{url}/reply").json()["reply"] == "sent"
    else:
        decision = client.post(f"/api/approvals/{action['approval_id']}/decision", json={"approve": how == "approve"})
        assert decision.status_code == 200 and client.get(url).json()["reply"] == "sent"
    client.post(f"{url}/reply")
    [(message, _)] = replies  # once
    text = message.get_body("plain").get_content()
    assert {"approve": "Approved, ready for you to send", "reject": "- Rejected:", "now": "WAITING FOR YOUR"}[how] in text
    assert ("WAITING FOR YOUR" in text) == (how == "now")
