"""Entering stock by hand, and the progress the Guide shows."""

import pytest
from sqlalchemy import select

from app.database.models import InventoryItem, PurchaseOrder, StockMovement
from tests.test_autopilot import owner  # noqa: F401
from tests.test_assistant import sign_in  # noqa: F401

NEW = {"name": "Chai mix 1 kg", "sku": "TEA-1", "on_hand": "12.5", "unit_cost": "6.40",
       "unit_price": "11", "reorder_point": "5", "reorder_quantity": "20", "supplier_id": ""}


def post(client, capability, **inputs):
    return client.post("/api/agents/inventory/tasks", json={"capability": capability, "inputs": inputs})


def change(client, item, what, quantity):
    return post(client, "update_stock", item_id=str(item.id), change=what, quantity=str(quantity))


def now(response):
    assert response.status_code == 201, response.text
    result = response.json()["result"]
    return float(next(f["value"] for f in result["figures"] if f["label"] == "Now"))


def test_add_an_item_then_keep_its_stock_right(owner, db):  # noqa: F811
    added = post(owner, "add_item", **NEW)
    assert added.status_code == 201 and "12.5 in stock" in added.json()["result"]["summary"]
    item = db.scalar(select(InventoryItem).where(InventoryItem.sku == "TEA-1"))
    assert item.supplier_id is None and item.origin == "user_provided"
    assert now(change(owner, item, "sold", 2.5)) == 10
    assert now(change(owner, item, "received", 20)) == 30
    assert now(change(owner, item, "returned", 1)) == 31
    assert now(change(owner, item, "counted", 4)) == 4
    assert now(change(owner, item, "counted", 4)) == 4  # nothing moved, so nothing recorded
    reasons = db.scalars(select(StockMovement.reason).where(
        StockMovement.item_id == item.id).order_by(StockMovement.id)).all()
    assert reasons == ["opening", "sale", "purchase", "return", "adjustment"]


@pytest.mark.parametrize(("field", "value"), [
    ("sku", "cof-101"), ("supplier_id", "999999"), ("reorder_quantity", "0"), ("unit_cost", "-1")])
def test_bad_items_are_explained(owner, field, value):  # noqa: F811
    response = post(owner, "add_item", **{**NEW, field: value})
    assert response.status_code == 422 and field in response.json()["error"]["fields"]


def test_cannot_sell_more_than_there_is(owner, db):  # noqa: F811
    cups = db.scalar(select(InventoryItem).where(InventoryItem.sku == "PKG-201"))
    response = change(owner, cups, "sold", 1)
    assert response.status_code == 422 and "Only 0" in response.json()["error"]["fields"]["quantity"]
    assert change(owner, cups, "received", 0).status_code == 422


def test_a_matching_delivery_finishes_its_order(owner, db):  # noqa: F811
    cups = db.scalar(select(InventoryItem).where(InventoryItem.sku == "PKG-201"))
    order = db.scalar(select(PurchaseOrder).where(PurchaseOrder.number == "PO-318"))
    part = change(owner, cups, "received", 20).json()["result"]
    db.refresh(order)
    assert order.status == "ordered" and "still shows" in part["notes"][0]
    change(owner, cups, "received", 120)
    db.refresh(order)
    assert order.status == "received" and order.received_on


def test_staff_cannot_change_stock(sign_in, db):  # noqa: F811
    client = sign_in("staff")
    cups = db.scalar(select(InventoryItem).where(InventoryItem.sku == "PKG-201"))
    assert change(client, cups, "received", 5).status_code == 403
    assert post(client, "add_item", **NEW).status_code == 403


def test_progress(owner):  # noqa: F811
    found = owner.get("/api/guide").json()
    assert found["stock"] and not found["task"] and not found["autopilot"]
    post(owner, "stock_levels")
    assert owner.get("/api/guide").json()["task"]
