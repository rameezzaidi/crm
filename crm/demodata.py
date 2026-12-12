"""Complete demo data: companies, contacts, products, deals, quotes, cases, knowledge base, campaigns, shipments with
milestones, freight quotes, customs, licences, e-mails, tasks, meetings - PLUS ready-made reports and dashboards.

Builds on teams.seed_demo (which creates the people-driven numbers the performance dashboards need) and then links
everything together. Every record, report and dashboard carries ' [demo]' in its name so remove_all_demo deletes exactly these."""
import random
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone

from core.audit import audit
from core.models import Tenant, User
from core.tenancy import tenant_tx

from . import teams
from .models import Dashboard, ObjectDef, Record, Report

TAG = teams.DEMO_TAG
COMPANIES = [("Al Noor Metals", "Metals", "Dubai", "UAE"), ("Karachi Coffee Traders", "Coffee", "Karachi", "Pakistan"), ("Gulf Commodities FZE", "Commodities", "Sharjah", "UAE"),
             ("Lahore Steel Works", "Manufacturing", "Lahore", "Pakistan"), ("Antwerp Diamond House", "Diamonds", "Antwerp", "Belgium"), ("Shenzhen Electronics Co", "Technology", "Shenzhen", "China"),
             ("Rotterdam Freight BV", "Logistics", "Rotterdam", "Netherlands"), ("Istanbul Textile Group", "Retail", "Istanbul", "Turkey"), ("Mumbai Spice Exports", "Commodities", "Mumbai", "India"),
             ("Nairobi Coffee Co-op", "Coffee", "Nairobi", "Kenya"), ("Hamburg Metals GmbH", "Metals", "Hamburg", "Germany"), ("Riyadh Trading Est.", "Retail", "Riyadh", "Saudi Arabia"),
             ("Singapore Bulk Pte", "Commodities", "Singapore", "Singapore"), ("Jebel Ali Logistics", "Logistics", "Dubai", "UAE"), ("Faisalabad Mills", "Manufacturing", "Faisalabad", "Pakistan"),
             ("London Bullion Ltd", "Metals", "London", "UK"), ("Colombo Tea Merchants", "Commodities", "Colombo", "Sri Lanka"), ("Doha Retail Group", "Retail", "Doha", "Qatar"),
             ("Dhaka Garments Ltd", "Manufacturing", "Dhaka", "Bangladesh"), ("Cairo Imports", "Other", "Cairo", "Egypt"), ("Toronto Tech Supply", "Technology", "Toronto", "Canada"),
             ("Sydney Mining Supplies", "Metals", "Sydney", "Australia"), ("Jakarta Coffee Exports", "Coffee", "Jakarta", "Indonesia"), ("Casablanca Freight", "Logistics", "Casablanca", "Morocco")]
PEOPLE = [("Ahmed Raza", "Purchasing Manager"), ("Sara Khan", "Operations Head"), ("Omar Al Farsi", "Director"), ("Fatima Noor", "Finance Manager"), ("Hassan Ali", "Logistics Coordinator"),
          ("Ayesha Malik", "CEO"), ("Bilal Ahmed", "Import Manager"), ("Zainab Hussain", "Procurement Lead"), ("Imran Sheikh", "Owner"), ("Maria Chen", "Supply Chain Manager")]
PRODUCTS = [("Copper cathode", "Metals", 9200), ("Aluminium ingots", "Metals", 2400), ("Arabica green coffee", "Coffee", 4800), ("Robusta green coffee", "Coffee", 3100),
            ("Rough diamonds (parcel)", "Diamonds", 45000), ("Polished diamonds (parcel)", "Diamonds", 62000), ("Basmati rice", "Commodities", 1100), ("Sea freight FCL 40ft", "Logistics", 3800),
            ("Air freight per kg", "Logistics", 4), ("Customs clearance service", "Logistics", 350), ("Warehousing per pallet", "Logistics", 25), ("Steel coils", "Manufacturing", 780)]
PORTS = [("Karachi", "Rotterdam"), ("Dubai", "Karachi"), ("Shenzhen", "Karachi"), ("Mombasa", "Dubai"), ("Antwerp", "Mumbai"), ("Singapore", "Jebel Ali"), ("Hamburg", "Karachi"), ("Colombo", "Dubai")]
COMMODITY = ["Copper cathodes", "Green coffee", "Aluminium ingots", "Rice", "Steel coils", "Electronics", "Textiles", "Tea"]
CASE_SUBJECTS = ["Shipment delayed at port", "Invoice amount mismatch", "Damaged cargo reported", "Need updated delivery date", "Customs document missing", "Quote revision request",
                 "Tracking link not working", "Wrong consignee on B/L", "Request for credit note", "Container detention charges query"]
SOURCES = ["Website", "Referral", "Trade show", "Partner"]


def _dt(tz, d, h=10):
    return datetime.combine(d, time(h, random.randint(0, 59)), tzinfo=tz)


def seed_full(tenant_id, *, using="owner", seed=11):
    """Idempotent enough: running twice adds a second batch only if remove_all_demo was not run - so it removes the old demo first."""
    remove_all_demo(tenant_id, using=using)
    counts = dict(teams.seed_demo(tenant_id, using=using))
    rnd = random.Random(seed)
    random.seed(seed)
    with tenant_tx(tenant_id, using=using):
        tz = ZoneInfo(Tenant.objects.using(using).get(id=tenant_id).time_zone or "UTC")
        today = timezone.now().astimezone(tz).date()
        objs = {o.api_name: o for o in ObjectDef.objects.using(using).all()}
        users = list(User.objects.using(using).select_related("role").filter(status="active"))
        reps = [u for u in users if u.role and u.role.name in ("Sales Executive", "BD Executive")] or users
        mgrs = [u for u in users if u.role and "Manager" in u.role.name] or reps
        admin = next((u for u in users if u.role and u.role.name in ("Chairman", "Director")), users[0])

        def add(api, owner, name, data, when=None):
            when = when or _dt(tz, today - timedelta(days=rnd.randint(0, 120)))
            r = Record.objects.using(using).create(tenant_id=tenant_id, object_def_id=objs[api].id, owner_id=owner.id, created_by_id=owner.id, updated_by_id=owner.id,
                                                   name=name + TAG, data={"name": name + TAG, **data})
            Record.objects.using(using).filter(id=r.id).update(created_at=when, updated_at=when)
            counts[api] = counts.get(api, 0) + 1
            return r

        accounts, contacts, products = [], [], []
        for n, ind, city, ctry in COMPANIES:
            a = add("account", rnd.choice(reps), n, {"industry": ind, "billing_city": city, "billing_country": ctry, "website": "https://example.com", "phone": f"+971-4-{rnd.randint(1000000, 9999999)}",
                                                      "annual_revenue": rnd.randint(2, 90) * 1_000_000, "employees": rnd.randint(20, 4000)})
            accounts.append(a)
            for i in range(rnd.randint(2, 4)):
                p = rnd.choice(PEOPLE)
                contacts.append(add("contact", a.owner, f"{p[0]} ({n.split()[0]})", {"account": str(a.id), "title": p[1], "email": f"contact{len(contacts)}@example.com", "phone": f"+92-300-{rnd.randint(1000000, 9999999)}", "department": rnd.choice(["Purchasing", "Operations", "Finance", "Logistics"])}))
        by_acc = {}
        for c in contacts:
            by_acc.setdefault(c.data["account"], []).append(c)
        for n, fam, price in PRODUCTS:
            products.append(add("product", admin, n, {"code": "P-" + str(rnd.randint(1000, 9999)), "family": fam, "unit_price": price, "active": True}))

        # link the people-driven demo records (deals, quotes, shipments, events, tasks, leads) to companies and contacts
        for api in ("opportunity", "quote", "shipment", "event", "task"):
            for rec in Record.objects.using(using).filter(object_def_id=objs[api].id, name__endswith=TAG, data__account__isnull=True):
                a = rnd.choice(accounts)
                d = dict(rec.data)
                d["account"] = str(a.id)
                if api in ("opportunity", "event", "task"):
                    d["contact"] = str(rnd.choice(by_acc[str(a.id)]).id)
                if api == "quote":
                    p = rnd.choice(products)
                    q = rnd.randint(1, 20)
                    d.update({"product": str(p.id), "quantity": q, "unit_price": p.data["unit_price"], "status": d.get("status", "Draft"), "valid_until": (today + timedelta(days=rnd.randint(7, 45))).isoformat()})
                if api == "shipment":
                    o, de = rnd.choice(PORTS)
                    st = d.get("status", "Booked")
                    etd = (rec.created_at.astimezone(tz).date() + timedelta(days=rnd.randint(2, 10)))
                    d.update({"origin": o, "destination": de, "direction": rnd.choice(["Import", "Export"]), "commodity": rnd.choice(COMMODITY), "weight_kg": rnd.randint(2000, 24000),
                              "volume_cbm": rnd.randint(10, 68), "container_no": f"MSKU{rnd.randint(1000000, 9999999)}", "bl_number": f"BL{rnd.randint(100000, 999999)}", "etd": etd.isoformat(),
                              "eta": (etd + timedelta(days=rnd.randint(8, 30))).isoformat(), "last_status": st})
                    if st == "Delivered":
                        d["delivered_date"] = min(etd + timedelta(days=rnd.randint(10, 30)), today).isoformat()
                Record.objects.using(using).filter(id=rec.id).update(data=d)
        for rec in Record.objects.using(using).filter(object_def_id=objs["lead"].id, name__endswith=TAG, data__email__isnull=True)[:2000]:
            d = dict(rec.data)
            d.update({"email": f"lead{rnd.randint(10000, 99999)}@example.com", "phone": f"+92-321-{rnd.randint(1000000, 9999999)}", "industry": rnd.choice(["Metals", "Coffee", "Commodities", "Logistics", "Technology"]),
                      "title": rnd.choice(["Buyer", "Manager", "Director", "Owner"])})
            Record.objects.using(using).filter(id=rec.id).update(data=d)

        # shipments: milestones, customs, freight quotes
        ships = list(Record.objects.using(using).filter(object_def_id=objs["shipment"].id, name__endswith=TAG))
        for s in ships[:90]:
            base = s.created_at.astimezone(tz)
            steps = ["Booking confirmed", "Cargo picked up", "Departed origin port", "Arrived at transshipment", "Arrived at destination port", "Delivered"]
            upto = {"Booked": 1, "In transit": 3, "Delivered": 6}.get(s.data.get("status"), 2)
            for i, m in enumerate(steps[:upto]):
                add("shipment_event", s.owner, f"{m}", {"shipment": str(s.id), "event_time": (base + timedelta(days=i * 4)).isoformat(), "location": rnd.choice([s.data.get("origin", ""), s.data.get("destination", ""), "At sea"]), "public": True}, base + timedelta(days=i * 4))
            if s.data.get("status") in ("Delivered", "In transit"):
                cleared = s.data.get("status") == "Delivered"
                add("customs_entry", s.owner, f"GD-{rnd.randint(100000, 999999)}", {"shipment": str(s.id), "type": s.data.get("direction", "Import"), "hs_code": rnd.choice(["7403.11", "0901.11", "7601.10", "1006.30", "7208.10"]),
                                                                                    "declared_value": rnd.randint(20, 400) * 1000, "duty_amount": rnd.randint(1, 40) * 1000, "status": "Cleared" if cleared else rnd.choice(["Filed", "Assessed", "Held"]),
                                                                                    "filed_date": (base.date() + timedelta(days=5)).isoformat(), **({"cleared_date": (base.date() + timedelta(days=9)).isoformat()} if cleared else {})}, base)
        for i in range(30):
            a = rnd.choice(accounts)
            o, de = rnd.choice(PORTS)
            cost = rnd.randint(8, 40) * 100
            mp = rnd.choice([8, 10, 12, 15])
            add("freight_quote", rnd.choice(reps), f"FQ {o}-{de} {rnd.randint(100, 999)}", {"account": str(a.id), "mode": rnd.choice(["Sea FCL", "Air", "Road", "Sea LCL"]), "origin": o, "destination": de,
                                                                                         "commodity": rnd.choice(COMMODITY), "weight_kg": rnd.randint(500, 20000), "cost": cost, "margin_percent": mp, "price": round(cost * (1 + mp / 100)),
                                                                                         "valid_until": (today + timedelta(days=rnd.randint(-10, 30))).isoformat(), "status": rnd.choice(["Draft", "Sent", "Accepted", "Rejected", "Expired"])})
        for i, a in enumerate(accounts[:12]):
            exp = today + timedelta(days=rnd.choice([-20, 15, 40, 90, 200, 400]))
            add("licence", admin, f"{rnd.choice(['Import licence', 'Customs broker', 'Dangerous goods', 'Warehouse'])} {a.name.split(TAG)[0].split()[0]}",
                {"account": str(a.id), "type": rnd.choice(["Import licence", "Export licence", "Customs broker", "Dangerous goods", "Warehouse"]), "number": f"LIC-{rnd.randint(10000, 99999)}",
                 "issue_date": (exp - timedelta(days=365)).isoformat(), "expiry_date": exp.isoformat(), "status": "Expired" if exp < today else "Active"})

        # customer service
        cases = []
        for i in range(60):
            a = rnd.choice(accounts)
            st = rnd.choice(["New", "In progress", "In progress", "Waiting on customer", "Escalated", "Resolved", "Closed", "Closed"])
            pr = rnd.choice(["Low", "Medium", "Medium", "High", "Critical"])
            when = _dt(tz, today - timedelta(days=rnd.randint(0, 90)))
            d = {"case_number": f"C-{10000 + i}", "account": str(a.id), "contact": str(rnd.choice(by_acc[str(a.id)]).id), "status": st, "priority": pr, "origin": rnd.choice(["Phone", "Email", "Web", "WhatsApp"]),
                 "type": rnd.choice(["Question", "Problem", "Complaint", "Request"]), "queue": rnd.choice(["General support", "Technical", "Billing", "Logistics"]),
                 "sla_due": (when + timedelta(hours=rnd.choice([4, 8, 24, 48]))).isoformat(), "description": "Customer reported an issue. Details recorded by the support team."}
            if st in ("Resolved", "Closed"):
                d.update({"closed_at": (when + timedelta(hours=rnd.randint(2, 70))).isoformat(), "resolution": "Resolved after checking with the operations team."})
            c = add("case", rnd.choice(users), rnd.choice(CASE_SUBJECTS), d, when)
            cases.append(c)
            for j in range(rnd.randint(1, 3)):
                add("case_comment", c.owner, "Update", {"case": str(c.id), "body": rnd.choice(["Checking with the carrier.", "Customer informed by phone.", "Document received and verified.", "Escalated to the manager."]), "is_public": rnd.random() < 0.6}, when + timedelta(hours=j * 3 + 1))
        for t, cat in [("How to track your shipment", "How-to"), ("What documents are needed for customs clearance", "How-to"), ("Container detention and demurrage explained", "FAQ"), ("Delayed shipment checklist", "Troubleshooting"),
                       ("Invoice and credit note policy", "Policy"), ("Dangerous goods booking rules", "Policy"), ("Updating a consignee on the bill of lading", "How-to"), ("Cargo damage claims process", "Troubleshooting")]:
            add("knowledge_article", admin, t, {"category": cat, "status": rnd.choice(["Published", "Published", "Draft"]), "tags": "shipping,support", "body": "Step by step guidance for the support team and customers."})

        # marketing: members + emails
        camps = list(Record.objects.using(using).filter(object_def_id=objs["campaign"].id, name__endswith=TAG))
        leads = list(Record.objects.using(using).filter(object_def_id=objs["lead"].id, name__endswith=TAG)[:300])
        for c in camps:
            for l in rnd.sample(leads, min(len(leads), rnd.randint(8, 25))):
                add("campaign_member", c.owner, f"{l.name.replace(TAG, '')}", {"campaign": str(c.id), "lead": str(l.id), "status": rnd.choice(["Sent", "Sent", "Responded", "Converted"])}, c.created_at)
        for i in range(70):
            a = rnd.choice(accounts)
            c = rnd.choice(by_acc[str(a.id)])
            out = rnd.random() < 0.7
            add("email_message", rnd.choice(reps), rnd.choice(["Quotation as discussed", "Shipment update", "Re: documents required", "Invoice attached", "Meeting follow-up"]),
                {"direction": "Outbound" if out else "Inbound", "status": "Sent" if out else "Received", "from_address": "sales@tiggroup.example" if out else c.data["email"], "to_address": c.data["email"] if out else "sales@tiggroup.example",
                 "sent_at": _dt(tz, today - timedelta(days=rnd.randint(0, 60))).isoformat(), "account": str(a.id), "contact": str(c.id), "body": "Dear customer, please find the details below."})
        for i in range(30):
            a = rnd.choice(accounts)
            add("task", rnd.choice(reps), rnd.choice(["Send revised quote", "Chase payment", "Prepare shipping documents", "Schedule review call"]),
                {"status": rnd.choice(["Not started", "In progress", "Completed", "Deferred"]), "priority": rnd.choice(["Low", "Normal", "High"]), "due_date": (today + timedelta(days=rnd.randint(-10, 20))).isoformat(), "account": str(a.id)})
        # a few leads/opportunities for managers too
        for m in mgrs[:3]:
            for i in range(3):
                a = rnd.choice(accounts)
                add("opportunity", m, f"Strategic deal {rnd.randint(100, 999)}", {"account": str(a.id), "stage": rnd.choice(["Proposal", "Negotiation", "Qualification"]), "amount": rnd.randint(80, 250) * 1000, "probability": 50,
                                                                                 "close_date": (today + timedelta(days=rnd.randint(15, 90))).isoformat(), "source": "Referral"})
        counts.update(_reports(tenant_id, objs, admin, using))
        audit(tenant_id, "demo.seed_full", detail=counts, using=using)
    return counts


def _reports(tenant_id, objs, admin, using):
    """(object, name, group_by, agg_op, agg_field, chart, filters, columns)"""
    defs = [
        ("opportunity", "Pipeline by stage", "stage", "sum", "amount", "bar", [], ["name", "account", "stage", "amount", "close_date"]),
        ("opportunity", "Deals won by lead source", "source", "count", "", "bar", [{"field": "stage", "op": "eq", "value": "Closed Won"}], ["name", "account", "amount", "source"]),
        ("opportunity", "Open pipeline value", "", "sum", "amount", "metric", [{"field": "stage", "op": "neq", "value": "Closed Won"}, {"field": "stage", "op": "neq", "value": "Closed Lost"}], ["name", "stage", "amount"]),
        ("opportunity", "Closed won revenue", "", "sum", "amount", "metric", [{"field": "stage", "op": "eq", "value": "Closed Won"}], ["name", "account", "amount", "close_date"]),
        ("opportunity", "Revenue won by month", "close_date", "sum", "amount", "bar", [{"field": "stage", "op": "eq", "value": "Closed Won"}], ["name", "amount", "close_date"]),
        ("lead", "Leads by status", "status", "count", "", "bar", [], ["name", "company", "status", "source"]),
        ("lead", "Leads by source", "source", "count", "", "bar", [], ["name", "company", "source", "status"]),
        ("lead", "Qualified leads", "", "count", "", "metric", [{"field": "status", "op": "eq", "value": "Qualified"}], ["name", "company", "estimated_value"]),
        ("quote", "Quotes by status", "status", "sum", "total", "bar", [], ["name", "account", "status", "total"]),
        ("case", "Cases by status", "status", "count", "", "bar", [], ["name", "case_number", "account", "priority", "status"]),
        ("case", "Cases by priority", "priority", "count", "", "bar", [], ["name", "priority", "status", "queue"]),
        ("case", "Open critical cases", "", "count", "", "metric", [{"field": "priority", "op": "eq", "value": "Critical"}, {"field": "status", "op": "neq", "value": "Closed"}], ["name", "account", "status", "sla_due"]),
        ("campaign", "Campaign budget by type", "type", "sum", "budget", "bar", [], ["name", "type", "status", "budget", "actual_cost", "expected_revenue"]),
        ("shipment", "Shipments by status", "status", "count", "", "bar", [], ["name", "shipment_number", "account", "status", "eta"]),
        ("shipment", "Margin by mode", "mode", "sum", "margin", "bar", [], ["name", "mode", "freight_cost", "sell_price", "margin"]),
        ("shipment", "Total margin", "", "sum", "margin", "metric", [], ["name", "account", "margin"]),
        ("customs_entry", "Customs entries by status", "status", "count", "", "bar", [], ["name", "type", "status", "duty_amount"]),
        ("licence", "Licences by status", "status", "count", "", "bar", [], ["name", "type", "expiry_date", "status"]),
        ("freight_quote", "Freight quotes by status", "status", "sum", "price", "bar", [], ["name", "account", "price", "status"]),
        ("account", "Accounts by industry", "industry", "count", "", "bar", [], ["name", "industry", "billing_country", "annual_revenue"]),
        ("task", "Tasks by status", "status", "count", "", "bar", [], ["name", "status", "priority", "due_date"]),
    ]
    made = {}
    for api, name, gb, op, af, chart, flt, cols in defs:
        r = Report.objects.using(using).create(tenant_id=tenant_id, object_def_id=objs[api].id, name=name + TAG, columns=cols, filters=flt, group_by=gb, agg_op=op, agg_field=af, chart=chart, created_by_id=admin.id)
        made[name] = str(r.id)
    boards = {"Executive overview": ["Closed won revenue", "Open pipeline value", "Total margin", "Pipeline by stage", "Revenue won by month", "Shipments by status"],
              "Sales performance": ["Closed won revenue", "Open pipeline value", "Pipeline by stage", "Deals won by lead source", "Quotes by status", "Freight quotes by status"],
              "Marketing and leads": ["Qualified leads", "Leads by status", "Leads by source", "Campaign budget by type", "Accounts by industry"],
              "Customer service": ["Open critical cases", "Cases by status", "Cases by priority", "Tasks by status"],
              "Logistics operations": ["Total margin", "Shipments by status", "Margin by mode", "Customs entries by status", "Licences by status"]}
    for n, ws in boards.items():
        Dashboard.objects.using(using).create(tenant_id=tenant_id, name=n + TAG, widgets=[{"report_id": made[w], "title": w} for w in ws], created_by_id=admin.id)
    return {"report": len(defs), "dashboard": len(boards)}


def remove_all_demo(tenant_id, *, using="owner") -> int:
    with tenant_tx(tenant_id, using=using):
        n = Record.objects.using(using).filter(name__endswith=TAG).delete()[0]
        n += Dashboard.objects.using(using).filter(name__endswith=TAG).delete()[0]
        n += Report.objects.using(using).filter(name__endswith=TAG).delete()[0]
        if n:
            audit(tenant_id, "demo.remove_all", detail={"rows": n}, using=using)
    return n
