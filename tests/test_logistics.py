"""Phase 9: shipments, freight quotes, customs, licences, public tracking."""
from datetime import date, timedelta

import pytest
from django.test import Client

from core.errors import ApiError
from crm import logistics
from crm import service as crm


def test_shipment_numbering_milestones_margin(world):
    a = world.admin
    s1 = crm.create_record(a, "shipment", {"name": "Coffee to Karachi", "freight_cost": 1000, "sell_price": 1300, "eta": "2026-01-01"})
    s2 = crm.create_record(a, "shipment", {"name": "Second"})
    assert s1["data"]["shipment_number"] != s2["data"]["shipment_number"] and s1["data"]["shipment_number"].startswith("S-")
    assert len(s1["data"]["tracking_code"]) == 8 and s1["data"]["margin"] == 300 and s1["data"]["status"] == "Booked"
    crm.update_record(a, "shipment", s1["id"], {"status": "In transit"})
    crm.update_record(a, "shipment", s1["id"], {"status": "Delivered"})
    ev = crm.list_records(a, "shipment_event", filters={"shipment": s1["id"]})["items"]
    assert sorted(e["name"] for e in ev) == ["Booked", "Delivered", "In transit"]
    assert crm.get_record(a, "shipment", s1["id"])["data"]["delivered_date"]


def test_quote_price_and_convert(world):
    a = world.admin
    acc = crm.create_record(a, "account", {"name": "Importer Co"})
    q = crm.create_record(a, "freight_quote", {"name": "KHI-DXB", "account": acc["id"], "mode": "Sea FCL", "origin": "Karachi", "destination": "Dubai", "cost": 2000})
    assert q["data"]["price"] == 2300 and q["data"]["status"] == "Draft"
    s = logistics.convert_quote(a, q["id"])
    assert s["data"]["account"] == acc["id"] and s["data"]["sell_price"] == 2300 and s["data"]["margin"] == 300 and s["data"]["origin"] == "Karachi"
    q2 = crm.get_record(a, "freight_quote", q["id"])["data"]
    assert q2["status"] == "Accepted" and q2["shipment"] == s["id"]
    with pytest.raises(ApiError) as e:
        logistics.convert_quote(a, q["id"])
    assert e.value.status == 409


def test_overview_late_licences_customs(world):
    a = world.admin
    today = date.today()
    crm.create_record(a, "shipment", {"name": "Late one", "eta": (today - timedelta(days=3)).isoformat(), "status": "In transit"})
    crm.create_record(a, "shipment", {"name": "Fine", "eta": (today + timedelta(days=3)).isoformat()})
    crm.create_record(a, "shipment", {"name": "Done", "eta": (today - timedelta(days=9)).isoformat(), "status": "Delivered"})
    crm.create_record(a, "licence", {"name": "Import licence", "expiry_date": (today + timedelta(days=10)).isoformat(), "status": "Active"})
    crm.create_record(a, "licence", {"name": "Old permit", "expiry_date": (today - timedelta(days=5)).isoformat(), "status": "Active"})
    crm.create_record(a, "licence", {"name": "Far", "expiry_date": (today + timedelta(days=400)).isoformat()})
    crm.create_record(a, "customs_entry", {"name": "GD-1", "status": "Held"})
    o = logistics.overview(a)
    assert o["late_count"] == 1 and o["late"][0]["days_late"] == 3 and o["active"] == 2
    assert o["licences_due_30"] == 1 and o["licences_expired"] == 1 and [x["title"] for x in o["licences_expiring"]] == ["Old permit", "Import licence"]
    assert o["customs_held"] == 1


def test_public_tracking_needs_number_and_code(world):
    a = world.admin
    s = crm.create_record(a, "shipment", {"name": "Secret cargo", "freight_cost": 5, "sell_price": 9, "origin": "A", "destination": "B"})
    n, code = s["data"]["shipment_number"], s["data"]["tracking_code"]
    c = Client()
    r = c.get(f"/api/public/track/acme?number={n}&code={code}")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "Booked" and body["events"][0]["name"] == "Booked"
    assert "sell_price" not in body and "freight_cost" not in body and "margin" not in str(body)
    assert c.get(f"/api/public/track/acme?number={n}&code=WRONGCODE").status_code == 404
    assert c.get(f"/api/public/track/acme?number={n.lower()}&code={code.lower()}").status_code == 200
    assert c.get(f"/api/public/track/nobody?number={n}&code={code}").status_code == 404
    assert c.get("/api/public/track/acme").status_code == 404
    assert c.get("/track/acme").status_code == 200
    # internal milestones stay hidden
    crm.create_record(a, "shipment_event", {"name": "Internal note", "shipment": s["id"], "public": False})
    assert [e["name"] for e in c.get(f"/api/public/track/acme?number={n}&code={code}").json()["events"]] == ["Booked"]
