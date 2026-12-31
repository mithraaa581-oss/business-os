"""The demo visit, health history, reviewed warnings, simulator, collaborations and audit chain."""

from contextlib import nullcontext
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from app.agents.finance import FinanceAgent
from app.api.assistant import session_opener
from app.api.authentication import demo_throttle
from app.core.config import get_settings
from app.database.models import (
    AgentTask, Approval, Attendance, Complaint, Customer, Employee, Expense, InventoryItem, Invoice,
    Organisation, Payment, SalesOrder, SalesOrderLine, StockMovement, Supplier, User, Workflow,
)
from app.main import app
from app.orchestrator import collaboration
from app.seed_nexora import NexoraBuilder
from app.services import ai_service, audit_service, demo_service
from app.services.alert_service import find_alerts
from app.services.dashboard_service import build_health, build_health_history
from app.services.simulator_service import Scenario, simulate
from tests.conftest import TODAY


@pytest.fixture
def visit(client, db):
    demo_throttle.clear()
    app.dependency_overrides[session_opener] = lambda: lambda: nullcontext(db)

    def _visit():
        response = client.post("/api/auth/demo")
        assert response.status_code == 201, response.text
        return response.json()

    return _visit


def ago(days):
    return TODAY - timedelta(days=days)


# --- Demo visits -----------------------------------------------------------


def test_each_visit_is_a_separate_labelled_company(visit, client, db):
    first = visit()
    waiting = client.get("/api/approvals").json()
    assert first["organisation"]["is_demo"] and first["organisation"]["name"] == "Nexora Retail"
    assert len(waiting) == 4 and all(a["impact"] and a["can_decide"] for a in waiting)
    client.post(f"/api/approvals/{waiting[0]['id']}/decision", json={"approve": False})
    second = visit()
    assert second["organisation"]["id"] != first["organisation"]["id"]
    assert client.get(f"/api/tasks/{waiting[0]['task_id']}").status_code == 404
    assert {a["status"] for a in client.get("/api/approvals").json()} == {"pending"}


def test_the_demo_shows_every_kind_of_problem(visit, client, db):
    visit()
    kinds = {a["kind"] for a in client.get("/api/dashboard").json()["alerts"]}
    assert kinds == {
        "overdue_invoice", "low_stock", "supplier_delay", "unresolved_complaint", "duplicate_bill",
        "compliance_deadline", "missing_document", "unusual_expense", "declining_sales",
        "rising_complaints", "attendance"}
    assert client.get("/api/analytics?months=6").json()["money"]["profit"]
    assert len(client.get("/api/workflows").json()) == 1


def test_the_demo_works_on_any_date(db, monkeypatch):
    from datetime import date
    for day in (date(2026, 3, 1), date(2026, 5, 31), date(2027, 1, 4)):
        monkeypatch.setattr(demo_service, "local_today", lambda _, day=day: day)
        monkeypatch.setattr("app.services.agent_service.local_today", lambda _, day=day: day)
        user = demo_service.create_visit(db)
        kinds = {a.kind for a in find_alerts(db, user.organisation_id, day, True, True)}
        assert {"declining_sales", "low_stock", "overdue_invoice", "attendance"} <= kinds
        score = build_health(db, user.organisation_id, day, True).score
        assert 40 < score < 85


def test_old_visits_are_removed_and_real_companies_are_not(visit, client, db, org):
    first = visit()["organisation"]["id"]
    org.is_demo = True  # another sample company, such as Northfield
    db.execute(text("UPDATE organisations SET created_at = now() - interval '25 hours'"))
    db.commit()
    visit()
    left = set(db.scalars(select(Organisation.id)))
    assert first not in left and org.id in left


def test_the_demo_can_be_turned_off_and_is_limited(visit, client, monkeypatch):
    monkeypatch.setattr(demo_throttle, "limit", 1)
    visit()
    assert client.post("/api/auth/demo").status_code == 429
    monkeypatch.setattr(get_settings(), "demo_enabled", False)
    assert client.post("/api/auth/demo").status_code == 404


def test_demo_visitors_can_be_kept_off_the_ai_key(visit, client, monkeypatch):
    visit()
    real = ai_service.Settings
    monkeypatch.setattr(ai_service, "Settings", lambda: real(demo_ai="no"))
    assert client.get("/api/assistant/status").json()["state"] == "error"
    assert client.post("/api/assistant/requests", json={"question": "How are we?"}).status_code == 503
    assert client.post("/api/workflows/plan", json={"goal": "Check the stock weekly"}).status_code == 503


# --- Health ----------------------------------------------------------------


def test_health_as_it_stood_on_an_earlier_day(db, org, add):
    customer = add(Customer, name="Acorn")
    invoice = add(Invoice, number="1", direction="receivable", customer_id=customer.id, status="issued",
                  issued_on=ago(40), due_on=ago(20), total=Decimal("100"))
    add(Payment, invoice_id=invoice.id, amount=Decimal("100"), paid_on=ago(5))
    add(Complaint, reference="C1", customer_id=customer.id, category="Delivery", subject="x", body="x",
        priority="normal", status="resolved", opened_on=ago(30), resolved_on=ago(10))

    def score(day):
        return {p.key: p.score for p in build_health(db, org.id, day, True).parts if p.score is not None}

    assert score(ago(25)) == {"collections": 100, "complaints": 0}
    assert score(ago(15)) == {"collections": 0, "complaints": 0}
    assert score(ago(7)) == {"collections": 0}
    assert score(TODAY) == {}
    history = build_health_history(db, org, True, weeks=12, today=TODAY)
    assert [p.on for p in history] == [ago(d) for d in (35, 28, 21, 14, 7)]


# --- New warnings ----------------------------------------------------------


@pytest.mark.parametrize(("recent", "severity"), [(81, None), (80, "warning"), (65, "critical")])
def test_declining_sales(db, org, add, recent, severity):
    customer = add(Customer, name="Acorn")
    for i in range(10):
        for tag, days, total in (("a", i, recent), ("b", 28 + i, 100)):
            add(Invoice, number=f"{tag}{i}", direction="receivable", customer_id=customer.id,
                status="issued", issued_on=ago(days), due_on=ago(-60), total=Decimal(total))
    found = [a for a in find_alerts(db, org.id, TODAY, True) if a.kind == "declining_sales"]
    assert [a.severity for a in found] == ([severity] if severity else [])
    assert not find_alerts(db, org.id, TODAY, False)


def test_attendance_is_only_for_people_who_may_see_it(db, org, add):
    person = add(Employee, employee_code="1", full_name="Kit Dale", job_title="Clerk",
                 department="Sales", started_on=ago(200))
    for back in (1, 3, 13, 14):
        add(Attendance, employee_id=person.id, work_date=ago(back), status="absent")
    found = find_alerts(db, org.id, TODAY, True, include_hr=True)
    assert [(a.kind, a.severity, a.evidence[0].value) for a in found] == [("attendance", "info", 3)]
    assert not find_alerts(db, org.id, TODAY, True)


def test_a_review_ends_when_the_warning_gets_worse(visit, client, db):
    visit()
    alerts = {a["kind"]: a for a in client.get("/api/dashboard").json()["alerts"]}
    lamp = next(a for a in client.get("/api/dashboard").json()["alerts"] if "floor lamp" in a["title"])
    assert lamp["severity"] == "warning" and lamp["since"] and lamp["review"] is None
    assert client.post(f"/api/alerts/{lamp['id']}/review").status_code == 204
    assert client.post(f"/api/alerts/{lamp['id']}/review").status_code == 204

    def now():
        return next(a for a in client.get("/api/dashboard").json()["alerts"] if a["id"] == lamp["id"])

    assert now()["review"]["by"] == "Alex Carter"
    item = db.get(InventoryItem, int(lamp["id"].split("-")[1]))
    held = db.scalar(select(func.sum(StockMovement.quantity)).where(StockMovement.item_id == item.id))
    db.add(StockMovement(organisation_id=item.organisation_id, item_id=item.id, quantity=-held,
                         reason="adjustment", moved_on=alerts["low_stock"]["since"]))
    db.commit()
    assert now()["severity"] == "critical" and now()["review"] is None
    assert client.post("/api/alerts/low_stock-0/review").status_code == 404


# --- Simulator -------------------------------------------------------------


@pytest.fixture
def shop(add):
    """100 days of records. In the last 90: 300 lamps at 20, costing 8, and 300 rugs at 10, costing 5."""
    customer, supplier = add(Customer, name="Acorn"), add(Supplier, name="Birch", lead_time_days=10)
    items = [add(InventoryItem, sku=n, name=n, supplier_id=supplier.id, unit_cost=cost, unit_price=price,
                 reorder_point=1, reorder_quantity=10)
             for n, cost, price in (("Lamp", 8, 20), ("Rug", 5, 10))]
    old = add(SalesOrder, number="0", customer_id=customer.id, status="delivered", ordered_on=ago(100),
              delivered_on=ago(99))
    add(SalesOrderLine, order_id=old.id, item_id=items[0].id, quantity=999, unit_price=20)
    order = add(SalesOrder, number="1", customer_id=customer.id, status="delivered", ordered_on=ago(30),
                delivered_on=ago(28))
    for item in items:
        add(SalesOrderLine, order_id=order.id, item_id=item.id, quantity=300, unit_price=item.unit_price)
        add(StockMovement, item_id=item.id, quantity=440, reason="opening", moved_on=ago(100))
        add(StockMovement, item_id=item.id, quantity=-280, reason="sale", moved_on=ago(28))
    add(Expense, description="Rent", category="Rent", amount=Decimal("3000"), incurred_on=ago(20))
    add(Employee, employee_code="1", full_name="K", job_title="Clerk", department="Sales",
        started_on=ago(200), monthly_salary=Decimal("500"))
    return items


def test_simulator_arithmetic(db, org, shop):
    lamp, rug = shop
    found = simulate(db, org, [
        Scenario(name="Down", demand=-20), Scenario(name="Dearer", supplier_prices=10),
        Scenario(name="No lamps", unavailable_item_id=lamp.id),
    ], True, TODAY)

    def money(o):
        return [int(v) for v in (o.sales, o.goods, o.operating, o.wages, o.profit)]

    # A month is a third of 90 days: sales 3000, goods 1300, costs 1000, wages 500.
    assert money(found.baseline) == [3000, 1300, 1000, 500, 200]
    down, dearer, none = (r.outcome for r in found.results)
    assert money(down) == [2400, 1040, 1000, 500, -140]
    assert money(dearer) == [3000, 1430, 1000, 500, 70]
    assert money(none) == [1000, 500, 1000, 500, -1000]
    assert [r.risk for r in found.results] == ["high", "high", "high"]
    assert "4.3%" in found.results[1].advice[0].text  # 130 of 3000
    assert [i.item for i in found.results[2].newly_at_risk] == ["Lamp"]
    assert [(i.name, str(i.share)) for i in found.items] == [("Lamp", "66.7"), ("Rug", "33.3")]


def test_more_demand_empties_shelves_sooner(db, org, shop):
    # 160 in stock at 5 a day lasts 32 days; with 200% more it lasts 10, as long as a delivery takes.
    calm, busy = simulate(db, org, [Scenario(name="a", demand=50), Scenario(name="b", demand=200)],
                          True, TODAY).results
    assert calm.outcome.items_at_risk == 0 and busy.outcome.items_at_risk == 0
    db.add(StockMovement(organisation_id=org.id, item_id=shop[1].id, quantity=-20, reason="adjustment",
                         moved_on=TODAY))
    db.flush()
    busy = simulate(db, org, [Scenario(name="b", demand=200)], True, TODAY).results[0]
    assert [(i.item, i.days_now, i.days_then, i.lead_days) for i in busy.newly_at_risk] == [
        ("Rug", 28, 9, 10)]


def test_simulator_is_read_only_and_guarded(visit, client, db, org, add):
    visit()
    before = db.scalar(text("SELECT count(*) FROM audit_logs"))
    body = {"scenarios": [{"name": "x", "demand": -20, "complaints": 50}]}
    found = client.post("/api/simulator", json=body).json()
    assert found["ready"] and found["results"][0]["outcome"]["wages"] and found["assumptions"]
    assert db.scalar(text("SELECT count(*) FROM audit_logs")) == before
    theirs = add(InventoryItem, sku="Z", name="Z", unit_cost=1, unit_price=2, reorder_point=1,
                 reorder_quantity=1)
    for bad, status in (({"name": "x", "unavailable_item_id": theirs.id}, 404),
                        ({"name": "x", "demand": -91}, 422), ({"name": "x", "sales": 5}, 422)):
        assert client.post("/api/simulator", json={"scenarios": [bad]}).status_code == status
    assert client.post("/api/simulator", json={"scenarios": [{"name": "x"}] * 4}).status_code == 422
    assert not simulate(db, org, [Scenario(name="x")], True, TODAY).ready


# --- Collaborations --------------------------------------------------------


def test_every_collaboration_runs_real_tasks(visit, client, db):
    visit()
    plans = client.get("/api/collaborations/playbooks").json()
    assert [p["key"] for p in plans] == [p.key for p in collaboration.PLAYBOOKS]
    for plan in plans:
        started = client.post("/api/collaborations", json={"playbook": plan["key"]})
        assert started.status_code == 202 and started.json()["report"] is None
        assert {s["status"] for s in started.json()["steps"]} == {"waiting"}
        found = client.get(f"/api/collaborations/{started.json()['id']}").json()
        assert found["status"] == "completed", [(s["title"], s["note"]) for s in found["steps"]]
        for step in found["steps"]:
            task = db.get(AgentTask, step["task"]["id"])
            assert f"{task.agent_key}.{task.capability}" == step["target"]
            assert step["started_at"] <= step["finished_at"]
        report = found["report"]
        assert [f["text"] for f in report["findings"]] == [
            s["task"]["result"]["summary"] for s in found["steps"]]
        assert report["actions"] and not report["missing"]
    # Preparing something never sends it for approval by itself.
    assert db.scalar(select(func.count(Approval.id))) == 4


def test_a_failed_step_holds_back_what_needs_it_and_can_be_retried(visit, client, db, monkeypatch):
    visit()
    def broken(*_):
        raise RuntimeError("no")
    with monkeypatch.context() as patch:
        patch.setattr(FinanceAgent, "overdue_payments", broken)
        run = client.post("/api/collaborations", json={"playbook": "cash"}).json()["id"]
    found = client.get(f"/api/collaborations/{run}").json()
    states = [s["status"] for s in found["steps"]]
    assert found["status"] == "partial"
    assert states == ["failed", "completed", "skipped", "skipped", "skipped", "skipped"]
    assert "Overdue payments" in found["steps"][2]["note"] and len(found["report"]["missing"]) == 5
    kept = found["steps"][1]["task"]["id"]
    assert client.post(f"/api/collaborations/{run}/retry").status_code == 202
    found = client.get(f"/api/collaborations/{run}").json()
    assert found["status"] == "completed" and found["steps"][1]["task"]["id"] == kept
    assert client.post(f"/api/collaborations/{run}/retry").status_code == 409


def test_collaborations_are_private_and_limited_by_role(visit, client, db):
    visit()
    run = client.post("/api/collaborations", json={"playbook": "stock"}).json()["id"]
    user = db.scalar(select(User).order_by(User.id.desc()).limit(1).where(User.role_key == "owner"))
    user.role_key = "staff"
    db.commit()
    db.expire_all()
    assert client.get("/api/collaborations/playbooks").json() == []
    assert client.post("/api/collaborations", json={"playbook": "stock"}).status_code == 404
    assert client.post("/api/simulator", json={}).status_code == 403
    assert client.get("/api/activity/integrity").status_code == 403
    visit()
    assert client.get(f"/api/collaborations/{run}").status_code == 404


# --- Audit chain -----------------------------------------------------------


def test_the_chain_shows_which_entry_was_changed(visit, client, db):
    organisation = visit()["organisation"]["id"]
    found = client.get("/api/activity/integrity").json()
    assert found["intact"] and found["entries"] > 5
    ids = db.scalars(text(f"SELECT id FROM audit_logs WHERE organisation_id = {organisation} ORDER BY id")).all()
    db.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER audit_logs_append_only"))
    db.execute(text(f"UPDATE audit_logs SET summary = 'x' WHERE id = {ids[2]}"))
    assert audit_service.verify(db, organisation)[1] == ids[2]


def test_the_chain_shows_a_missing_entry(visit, db):
    organisation = visit()["organisation"]["id"]
    ids = db.scalars(text(f"SELECT id FROM audit_logs WHERE organisation_id = {organisation} ORDER BY id")).all()
    db.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER audit_logs_append_only"))
    db.execute(text(f"DELETE FROM audit_logs WHERE id = {ids[2]}"))
    assert audit_service.verify(db, organisation)[1] == ids[3]


def test_deleting_a_visit_leaves_nothing_behind(visit, db):
    organisation = visit()["organisation"]["id"]
    db.execute(text(f"DELETE FROM organisations WHERE id = {organisation}"))
    assert not db.scalar(select(func.count(Workflow.id)).where(Workflow.organisation_id == organisation))


def test_demo_complaints_agree_with_their_orders(db):
    """A customer still waiting must not get a drafted reply saying the order was delivered."""
    user = demo_service.create_visit(db)
    rows = db.execute(
        select(Complaint, SalesOrder).join(SalesOrder, SalesOrder.id == Complaint.sales_order_id)
        .where(Complaint.organisation_id == user.organisation_id,
               Complaint.subject.in_(NexoraBuilder.NOT_ARRIVED))).all()
    assert len({order.id for _, order in rows}) == 2
    for complaint, order in rows:
        assert order.status == "shipped" and order.delivered_on is None
        assert order.promised_on < complaint.opened_on and order.customer_id == complaint.customer_id
