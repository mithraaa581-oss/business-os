"""BIZIQ and the Orchestrator. The real SDKs run against a stand-in server, so no test calls an AI provider."""

import json
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import anthropic
import httpx2 as httpx  # what the SDK uses
import pytest
from google.genai import types
from sqlalchemy import func, select

from app.api.assistant import session_opener
from app.core.config import Settings
from app.database.models import AgentTask, AssistantRequest, AuditLog, User
from app.main import app
from app.orchestrator import coordinator
from app.seed import create_demo
from app.agents import business_intelligence
from app.services import ai_claude, ai_gemini, ai_service

URL = "/api/assistant/requests"


class Fake:
    """A stand-in for a provider's server: replies in order and keeps what it was sent."""

    def __init__(self):
        self.replies, self.sent, self.model_error = [], [], None

    def text(self, text):
        self.replies.append(("text", text))

    def tools(self, *calls):
        self.replies.append(("tools", [
            (f"call_{len(self.replies)}_{i}", *call) for i, call in enumerate(calls)]))

    def end(self, how):
        self.replies.append(("end", how))

    def error(self, status, message):
        self.replies.append(("error", (status, message)))

    def __call__(self, http: httpx.Request) -> httpx.Response:
        if "/models/" in http.url.path:
            return self.failure(*self.model_error) if self.model_error else httpx.Response(
                200, json=self.model_info)
        self.sent.append(json.loads(http.content))
        kind, value = self.replies.pop(0)
        return self.failure(*value) if kind == "error" else httpx.Response(
            200, json=self.reply(kind, value))


class FakeClaude(Fake):
    model = "claude-opus-5-6"
    bad_key = (401, "invalid x-api-key")
    declined, declined_message = "refusal", "declined"
    cut_off = "max_tokens"
    no_credit = (400, "Your credit balance is too low")
    model_info = {"type": "model", "id": model, "display_name": "Claude Opus 5.6",
                  "created_at": "2026-01-01T00:00:00Z"}

    def failure(self, status, message):
        return httpx.Response(status, json={
            "type": "error", "error": {"type": "invalid_request_error", "message": message}})

    def reply(self, kind, value):
        content = {"text": lambda: [{"type": "text", "text": value}] if value else [],
                   "tools": lambda: [{"type": "tool_use", "id": i, "name": n, "input": v}
                                     for i, n, v in value],
                   "end": lambda: [{"type": "text", "text": "Half an ans"}]}[kind]()
        stop = {"text": "end_turn", "tools": "tool_use", "end": value}[kind]
        return {"id": "msg_1", "type": "message", "role": "assistant", "model": self.model,
                "content": content, "stop_reason": stop, "stop_sequence": None,
                "usage": {"input_tokens": 100, "output_tokens": 10}}

    def results(self):
        return [(r["tool_use_id"], r["is_error"], r["content"])
                for r in self.sent[-1]["messages"][-1]["content"]]

    def may_call(self, request):
        return self.sent[request]["tool_choice"]["type"] == "auto"

    def schemas(self):
        return {t["name"]: t["input_schema"] for t in self.sent[0]["tools"]}

    def system(self):
        return self.sent[0]["system"]


class FakeGemini(Fake):
    model = "gemini-3.8-flash"
    bad_key = (400, "API key not valid. API_KEY_INVALID")  # what Google really sends
    declined, declined_message = "failed", "stopped before answering"
    cut_off = "incomplete"
    no_credit = (402, "Your Prepay credit balance is depleted.")
    model_info = {"name": f"models/{model}"}

    def failure(self, status, message):
        return httpx.Response(status, json={"error": {"code": status, "message": message}})

    def reply(self, kind, value):
        steps = [{"type": "thought", "signature": "c2lnbmF0dXJl"}]
        if kind == "text" and value:
            steps.append({"type": "model_output", "content": [{"type": "text", "text": value}]})
        if kind == "tools":
            steps += [{"type": "function_call", "id": i, "name": n, "arguments": v}
                      for i, n, v in value]
        status = {"text": "completed", "tools": "requires_action", "end": value}[kind]
        return {"id": "", "model": self.model, "status": status, "steps": steps,
                "created": "2026-01-01T00:00:00Z", "updated": "2026-01-01T00:00:00Z",
                "usage": {"total_input_tokens": 100, "total_output_tokens": 4,
                          "total_thought_tokens": 6}}

    def results(self):
        found = []
        for step in reversed(self.sent[-1]["input"]):
            if step["type"] != "function_result":
                break
            found.insert(0, (step["call_id"], step["is_error"], step["result"]))
        return found

    def may_call(self, request):
        return self.sent[request]["generation_config"]["tool_choice"] == "auto"

    def schemas(self):
        return {t["name"]: t["parameters"] for t in self.sent[0]["tools"]}

    def system(self):
        return self.sent[0]["system_instruction"]


def use_settings(monkeypatch, **values):
    """Replaces the AI settings, so the developer's own keys are never used in a test."""
    blank = {"anthropic_api_key": "", "gemini_api_key": "", "ai_provider": ""}
    for module in (ai_service, ai_claude, ai_gemini):
        monkeypatch.setattr(module, "Settings", lambda: Settings(**{**blank, **values}))
    monkeypatch.setattr(ai_service, "_cached", None)


def connect_claude(monkeypatch):
    fake = FakeClaude()
    use_settings(monkeypatch, anthropic_api_key="test")
    monkeypatch.setattr(ai_claude, "_client", lambda: anthropic.Anthropic(
        api_key="test", max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(fake))))
    return fake


def connect_gemini(monkeypatch):
    fake = FakeGemini()
    use_settings(monkeypatch, gemini_api_key="test")
    monkeypatch.setattr(ai_gemini, "_busy_until", 0.0)
    monkeypatch.setattr(ai_gemini, "_http", lambda *_: types.HttpOptions(
        retry_options=types.HttpRetryOptions(attempts=1),
        client_args={"transport": httpx.MockTransport(fake)}))  # the SDK owns the connection
    return fake


@pytest.fixture
def claude(monkeypatch):
    return connect_claude(monkeypatch)


@pytest.fixture
def gemini(monkeypatch):
    return connect_gemini(monkeypatch)


@pytest.fixture(params=[connect_claude, connect_gemini], ids=["claude", "gemini"])
def ai(request, monkeypatch):
    return request.param(monkeypatch)


@pytest.fixture
def sign_in(client, db):
    create_demo(db, "a-demo-password")
    db.commit()
    app.dependency_overrides[session_opener] = lambda: lambda: nullcontext(db)

    def _sign_in(role):
        assert client.post("/api/auth/login", json={
            "email": f"{role}@northfield.example", "password": "a-demo-password",
        }).status_code == 200
        return client

    return _sign_in


def ask(client, question="How are we doing?"):
    response = client.post(URL, json={"question": question})
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "running"
    return client.get(f"{URL}/{response.json()['id']}").json()


def test_answers_from_agent_results(ai, sign_in, db):
    ai.tools(("inventory__reorder_plan", {}), ("finance__overdue_payments", {}))
    ai.text("Reorder soon.")
    client = sign_in("owner")
    found = ask(client, "What should we reorder?")
    assert (found["status"], found["answer"], found["error"]) == ("completed", "Reorder soon.", None)
    assert found["model"] == ai.model
    assert [t["agent_key"] for t in found["tasks"]] == ["inventory", "finance"]
    # Both results go back together, carrying the figures the agents really produced.
    results = ai.results()
    assert [r[:2] for r in results] == [("call_0_0", False), ("call_0_1", False)]
    assert json.loads(results[0][2])["summary"] == found["tasks"][0]["result"]["summary"]
    row = db.get(AssistantRequest, found["id"])
    assert (row.input_tokens, row.output_tokens) == (200, 20)
    assert db.scalar(select(AuditLog.id).where(AuditLog.action == "assistant.completed"))
    assert client.get(URL).json()[0]["question"] == "What should we reorder?"


def test_tools_describe_every_offered_task(ai, sign_in):
    ai.text("Hello.")
    ask(sign_in("owner"))
    schemas = ai.schemas()
    assert len(schemas) == 40 and "administration__import_records" not in schemas
    assert '"ui"' not in json.dumps(schemas)
    assert not any("description" in schema for schema in schemas.values())
    assert "Northfield" in ai.system()


def test_claude_request_has_only_accepted_settings(claude, sign_in):
    claude.tools(("inventory__reorder_plan", {}))
    claude.text("Hello.")
    ask(sign_in("owner"))
    assert claude.sent[0]["model"] == "claude-opus-5-6"
    assert not {"temperature", "top_p", "thinking"} & claude.sent[0].keys()
    assert claude.sent[1]["messages"][0] == claude.sent[0]["messages"][0]


def test_gemini_is_not_asked_to_store_and_gets_its_steps_back(gemini, sign_in):
    gemini.tools(("inventory__reorder_plan", {}))
    gemini.text("Hello.")
    ask(sign_in("owner"))
    assert all(sent["store"] is False for sent in gemini.sent)
    assert "previous_interaction_id" not in gemini.sent[1]
    question, thought, call, result = gemini.sent[1]["input"]
    assert [question] == gemini.sent[0]["input"]
    assert thought == {"type": "thought", "signature": "c2lnbmF0dXJl"}
    assert call == {"type": "function_call", "id": "call_0_0",
                    "name": "inventory__reorder_plan", "arguments": {}}
    assert result["name"] == "inventory__reorder_plan"


@pytest.mark.parametrize("fault", [(503, "high demand"), (429, "quota exceeded")])
def test_gemini_backup_takes_over_when_the_first_cannot_answer(gemini, sign_in, fault):
    gemini.tools(("inventory__reorder_plan", {}))
    gemini.error(*fault)
    gemini.text("Hello.")
    gemini.text("Hello again.")
    client = sign_in("owner")
    found = ask(client)
    assert found["status"] == "completed" and len(found["tasks"]) == 1
    assert ask(client)["answer"] == "Hello again."  # goes straight to the backup
    first, backup = "gemini-3.8-flash", "gemini-3.5-flash-lite"
    assert [sent["model"] for sent in gemini.sent] == [first, first, backup, backup]
    assert gemini.sent[2]["input"] == gemini.sent[1]["input"]


def test_gemini_backup_is_not_used_for_other_errors(gemini, sign_in):
    gemini.error(403, "not allowed")
    assert ask(sign_in("owner"))["status"] == "failed"
    assert len(gemini.sent) == 1


def test_role_limits_the_tools_and_is_enforced_again(ai, sign_in, db):
    ai.tools(("finance__overdue_payments", {}))
    ai.text("I can't see that.")
    found = ask(sign_in("staff"))
    assert "finance__overdue_payments" not in ai.schemas()
    assert ai.results()[0][1] is True
    assert found["tasks"] == [] and db.scalar(select(func.count(AgentTask.id))) == 0


@pytest.mark.parametrize("name", [
    "administration__import_records", "customer_service__log_complaint", "inventory__add_item",
    "inventory__update_stock", "finance__record_payment", "finance__add_bill",
    "compliance__complete_requirement", "nobody__nothing", "bad"])
def test_tasks_not_offered_cannot_run(ai, sign_in, db, name):
    ai.tools((name, {}))
    ai.text("No.")
    assert ask(sign_in("owner"))["status"] == "completed"
    assert ai.results()[0][1] is True
    assert db.scalar(select(func.count(AgentTask.id))) == 0


def test_stops_after_the_task_limit(ai, sign_in, monkeypatch):
    monkeypatch.setattr(coordinator, "MAX_TASKS", 1)
    ai.tools(("inventory__reorder_plan", {}), ("inventory__reorder_plan", {}))
    ai.text("Done.")
    found = ask(sign_in("owner"))
    assert len(found["tasks"]) == 1
    assert [r[1] for r in ai.results()] == [False, True]
    assert ai.may_call(0) and not ai.may_call(1)


def test_a_model_that_never_answers_is_stopped(ai, sign_in, monkeypatch):
    monkeypatch.setattr(coordinator, "MAX_ROUNDS", 2)
    for _ in range(3):
        ai.tools(("inventory__stock_levels", {}))
    found = ask(sign_in("owner"))
    assert found["status"] == "failed" and len(found["tasks"]) == 2
    assert not ai.may_call(2)


@pytest.mark.parametrize(("prepare", "message"), [
    (lambda ai: ai.error(*ai.no_credit), "credit"),
    (lambda ai: [ai.error(429, "slow down") for _ in range(2)], "usage limit"),
    (lambda ai: ai.error(404, "no such model"), "wasn't found"),
    (lambda ai: [ai.error(500, "boom") for _ in range(2)], "temporarily unavailable"),
    (lambda ai: ai.end(ai.declined), None),
    (lambda ai: ai.end(ai.cut_off), "too long"),
    (lambda ai: ai.text(""), "didn't return an answer"),
], ids=["credit", "limit", "model", "server", "declined", "cut-off", "empty"])
def test_failures_are_reported_and_never_answered(ai, sign_in, prepare, message):
    prepare(ai)
    found = ask(sign_in("owner"))
    assert found["status"] == "failed" and found["answer"] is None
    assert (message or ai.declined_message) in found["error"]


def test_unexpected_failure_is_not_leaked(claude, sign_in, monkeypatch):
    def broken(*_):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(coordinator, "tools_for", broken)
    found = ask(sign_in("owner"))
    assert found["status"] == "failed" and "secret" not in found["error"]


@pytest.mark.parametrize(("provider", "expected"), [
    ("", "GEMINI_API_KEY or ANTHROPIC_API_KEY"), ("gemini", "GEMINI_API_KEY"),
    ("claude", "ANTHROPIC_API_KEY")])
def test_without_a_key_nothing_is_accepted(sign_in, db, monkeypatch, tmp_path, provider, expected):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    for name in ("APPDATA", "USERPROFILE", "HOME", "XDG_CONFIG_HOME"):  # hide any real sign-in
        monkeypatch.setenv(name, str(tmp_path))
    use_settings(monkeypatch, ai_provider=provider)
    client = sign_in("owner")
    assert client.get("/api/assistant/status").json()["state"] == "not_configured"
    response = client.post(URL, json={"question": "Anything?"})
    assert response.status_code == 503
    assert expected in response.json()["error"]["message"]
    assert db.scalar(select(func.count(AssistantRequest.id))) == 0


def test_rejected_key_is_explained(ai, sign_in):
    ai.model_error = ai.bad_key
    found = sign_in("owner").get("/api/assistant/status").json()
    assert found["state"] == "error" and "rejected" in found["message"]


@pytest.mark.parametrize(("settings", "expected"), [
    ({}, "Claude"),
    ({"gemini_api_key": "g"}, "Gemini"),
    ({"anthropic_api_key": "a"}, "Claude"),
    ({"gemini_api_key": "g", "anthropic_api_key": "a"}, "Claude"),
    ({"gemini_api_key": "g", "anthropic_api_key": "a", "ai_provider": "gemini"}, "Gemini"),
])
def test_which_provider_is_used(monkeypatch, settings, expected):
    use_settings(monkeypatch, **settings)
    assert ai_service.provider().name == expected


def test_switching_provider_is_noticed_at_once(monkeypatch):
    connect_gemini(monkeypatch)
    assert ai_service.status().provider == "Gemini"
    remembered = ai_service._cached
    connect_claude(monkeypatch)
    monkeypatch.setattr(ai_service, "_cached", remembered)
    assert ai_service.status().provider == "Claude"


def test_questions_are_private_and_need_sign_in(claude, sign_in, client):
    assert client.get(URL).status_code == 401
    claude.text("Hello.")
    found = ask(sign_in("owner"))
    other = sign_in("manager")
    assert other.get(URL).json() == []
    assert other.get(f"{URL}/{found['id']}").status_code == 404


def test_one_question_at_a_time_until_it_goes_stale(claude, sign_in, db):
    client = sign_in("owner")
    owner = db.scalar(select(User).where(User.email == "owner@northfield.example"))
    running = AssistantRequest(organisation_id=owner.organisation_id, user_id=owner.id,
                               question="Earlier", status="running")
    db.add(running)
    db.commit()
    assert client.post(URL, json={"question": "Another?"}).status_code == 409
    running.created_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()
    claude.text("Hello.")
    assert ask(client)["status"] == "completed"
    assert db.get(AssistantRequest, running.id).status == "failed"


def test_long_tables_say_what_was_left_out():
    table = {"title": "T", "basis": "record", "totals": {"n": "50"},
             "columns": [{"key": "n", "label": "Number"}],
             "rows": [{"n": i, "id": i} for i in range(50)]}
    proposals = [{"kind": "x", "subject": "x:1", "title": "Order", "data": {"body": "Hello"}}]
    found = json.loads(coordinator.for_model(
        {"summary": "S", "tables": [table], "proposals": proposals}))
    assert found["proposals"] == ["Order"]
    sent = found["tables"][0]
    assert len(sent["rows"]) == 40 and sent["rows_not_shown"] == 10
    assert sent["rows"][0] == {"Number": 0} and sent["totals"] == {"Number": "50"}


@pytest.mark.parametrize("module", [ai_claude, ai_gemini])
def test_other_faults_are_not_reported_as_a_missing_key(monkeypatch, module):
    def broken(*_, **__):
        raise TypeError("unexpected argument")

    use_settings(monkeypatch, ai_provider=module.name.lower())
    monkeypatch.setattr(module, "_client", broken)
    assert ai_service.status().state == "error"


def test_clearing_history_keeps_approvals_and_other_peoples_questions(claude, sign_in, db):
    claude.text("Hello.")
    ask(sign_in("manager"))
    claude.tools(("inventory__reorder_plan", {}))
    claude.text("Order soon.")
    client = sign_in("owner")
    task = ask(client)["tasks"][0]["id"]
    assert client.post("/api/approvals", json={"task_id": task, "proposal": 0}).status_code == 201
    assert client.delete(URL).status_code == 204
    assert client.get(URL).json() == []
    assert len(client.get("/api/approvals").json()) == 1
    assert client.get(f"/api/tasks/{task}").status_code == 200
    assert db.scalar(select(func.count(AssistantRequest.id))) == 1


# --- Follow-up questions and planned workflows ------------------------------


def test_a_follow_up_is_shown_what_came_before(claude, sign_in):
    client = sign_in("owner")
    claude.text("Two invoices are late.")
    first = ask(client, "Who owes us money?")
    claude.text("The Copper Kettle.")
    response = client.post(URL, json={"question": "Who is the worst?", "follows_id": first["id"]})
    found = client.get(f"{URL}/{response.json()['id']}").json()
    assert [q["question"] for q in found["earlier"]] == ["Who owes us money?"]
    sent = json.dumps(claude.sent[-1]["messages"][0])
    assert "Two invoices are late." in sent and "Who is the worst?" in sent
    client = sign_in("manager")  # someone else's question can't be followed
    assert client.post(URL, json={"question": "And then?", "follows_id": first["id"]}).status_code == 404


GOAL = {"goal": "Check stock every Monday and prepare orders"}
PLAN = {"name": "Monday stock", "explanation": "Checks the stock, then prepares orders for low items.",
        "steps": [{"target": "inventory.stock_levels", "send_for_approval": True},
                  {"target": "inventory.reorder_plan", "send_for_approval": True}],
        "schedule": {"weekdays": [0], "at": "08:00"}}


def test_plans_a_workflow_without_saving_it(ai, sign_in):
    client = sign_in("owner")
    ai.tools(("workflow__propose", {**PLAN, "steps": [{"target": "inventory.fly"}]}))
    ai.tools(("workflow__propose", PLAN))
    found = client.post("/api/workflows/plan", json=GOAL).json()
    # Only a step that prepares something can send it, whatever the model says.
    assert [s["send_for_approval"] for s in found["plan"]["steps"]] == [False, True]
    assert found["plan"]["schedule"]["weekdays"] == [0]
    assert client.get("/api/workflows").json() == []
    body = {k: found["plan"][k] for k in ("name", "steps", "schedule")}
    assert client.post("/api/workflows", json=body).status_code == 201


def test_says_so_when_no_task_fits(claude, sign_in):
    client = sign_in("owner")
    claude.text("No agent can book flights.")
    response = client.post("/api/workflows/plan", json={"goal": "Book flights to Paris for me"})
    assert response.status_code == 422 and response.json()["error"]["message"] == "No agent can book flights."


def test_a_plan_stays_within_the_role(claude, sign_in):
    client = sign_in("staff")
    for _ in range(2):
        claude.tools(("workflow__propose", {**PLAN, "steps": [{"target": "finance.overdue_payments"}]}))
    assert client.post("/api/workflows/plan", json=GOAL).status_code == 422
    assert "finance.overdue_payments" not in claude.system()


@pytest.mark.parametrize(("waiting", "written", "expected"), [
    (4, "None needed", "4 items are waiting for a decision on the Approvals page."),
    (1, "None needed.", "1 item is waiting for a decision on the Approvals page."),
    (0, "None needed", "None needed"),
    (4, "Approve the lamp order.", "Approve the lamp order."),
])
def test_an_answer_cannot_deny_waiting_approvals(waiting, written, expected):
    task = AgentTask(result={"figures": [
        {"label": business_intelligence.WAITING, "value": waiting, "format": "number"}]})
    answer = f"Finding: Busy.\nApproval: {written}"
    assert coordinator.correct_approval(answer, [task, AgentTask(result=None)]) \
        == f"Finding: Busy.\nApproval: {expected}"
