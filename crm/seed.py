"""Standard objects every tenant starts with: Account, Contact (phase 2) and Lead, Product, Opportunity, Quote (phase 3)."""
from core.models import Profile
from core.tenancy import tenant_tx

from .models import FieldDef, ObjectDef, ObjectPermission

INDUSTRIES = ["Metals", "Coffee", "Commodities", "Diamonds", "Logistics", "Manufacturing", "Retail", "Technology", "Other"]

ACCOUNT_FIELDS = [
    ("name", "Account name", "text", dict(required=True, max_length=255)),
    ("industry", "Industry", "picklist", dict(picklist_values=INDUSTRIES)),
    ("website", "Website", "url", {}),
    ("phone", "Phone", "phone", {}),
    ("annual_revenue", "Annual revenue", "currency", {}),
    ("employees", "Employees", "number", {}),
    ("billing_city", "Billing city", "text", {}),
    ("billing_country", "Billing country", "text", {}),
    ("description", "Description", "longtext", {}),
]
CONTACT_FIELDS = [
    ("name", "Full name", "text", dict(required=True, max_length=255)),
    ("account", "Account", "lookup", dict(lookup="account")),
    ("title", "Job title", "text", {}),
    ("email", "Email", "email", {}),
    ("phone", "Phone", "phone", {}),
    ("department", "Department", "text", {}),
    ("birthdate", "Birthdate", "date", {}),
    ("notes", "Notes", "longtext", {}),
]

LEAD_STATUS = ["New", "Contacted", "Qualified", "Unqualified", "Converted"]
LEAD_SOURCE = ["Website", "Referral", "Trade show", "Cold call", "Email", "Social media", "Partner", "Other"]
STAGES = ["Prospecting", "Qualification", "Proposal", "Negotiation", "Closed Won", "Closed Lost"]
QUOTE_STATUS = ["Draft", "Sent", "Accepted", "Rejected"]
LEAD_FIELDS = [
    ("name", "Full name", "text", dict(required=True, max_length=255)),
    ("company", "Company", "text", {}),
    ("title", "Job title", "text", {}),
    ("email", "Email", "email", {}),
    ("phone", "Phone", "phone", {}),
    ("status", "Status", "picklist", dict(picklist_values=LEAD_STATUS)),
    ("source", "Lead source", "picklist", dict(picklist_values=LEAD_SOURCE)),
    ("industry", "Industry", "picklist", dict(picklist_values=INDUSTRIES)),
    ("estimated_value", "Estimated value", "currency", {}),
    ("notes", "Notes", "longtext", {}),
    ("converted_account", "Converted account", "lookup", dict(lookup="account")),
    ("converted_opportunity", "Converted opportunity", "lookup", dict(lookup="opportunity")),
]
PRODUCT_FIELDS = [
    ("name", "Product name", "text", dict(required=True, max_length=255)),
    ("code", "Product code", "text", {}),
    ("family", "Family", "picklist", dict(picklist_values=INDUSTRIES)),
    ("unit_price", "List price", "currency", {}),
    ("active", "Active", "checkbox", {}),
    ("description", "Description", "longtext", {}),
]
OPP_FIELDS = [
    ("name", "Opportunity name", "text", dict(required=True, max_length=255)),
    ("account", "Account", "lookup", dict(lookup="account")),
    ("contact", "Primary contact", "lookup", dict(lookup="contact")),
    ("stage", "Stage", "picklist", dict(picklist_values=STAGES, required=True)),
    ("amount", "Amount", "currency", {}),
    ("probability", "Probability (%)", "percent", {}),
    ("close_date", "Expected close date", "date", {}),
    ("source", "Lead source", "picklist", dict(picklist_values=LEAD_SOURCE)),
    ("next_step", "Next step", "text", {}),
    ("description", "Description", "longtext", {}),
]
QUOTE_FIELDS = [
    ("name", "Quote name", "text", dict(required=True, max_length=255)),
    ("opportunity", "Opportunity", "lookup", dict(lookup="opportunity")),
    ("account", "Account", "lookup", dict(lookup="account")),
    ("status", "Status", "picklist", dict(picklist_values=QUOTE_STATUS)),
    ("valid_until", "Valid until", "date", {}),
    ("product", "Product", "lookup", dict(lookup="product")),
    ("quantity", "Quantity", "number", {}),
    ("unit_price", "Unit price", "currency", {}),
    ("discount_percent", "Discount (%)", "percent", {}),
    ("tax_percent", "Tax (%)", "percent", {}),
    ("total", "Total (calculated)", "currency", {}),
    ("terms", "Terms", "longtext", {}),
]

CASE_STATUS = ["New", "In progress", "Waiting on customer", "Escalated", "Resolved", "Closed"]
CASE_PRIORITY = ["Low", "Medium", "High", "Critical"]
CASE_ORIGIN = ["Phone", "Email", "Web", "WhatsApp", "Walk-in"]
CASE_TYPE = ["Question", "Problem", "Complaint", "Request"]
CASE_QUEUE = ["General support", "Technical", "Billing", "Logistics"]
CASE_FIELDS = [
    ("name", "Subject", "text", dict(required=True, max_length=255)),
    ("case_number", "Case number", "text", {}),
    ("account", "Account", "lookup", dict(lookup="account")),
    ("contact", "Contact", "lookup", dict(lookup="contact")),
    ("status", "Status", "picklist", dict(picklist_values=CASE_STATUS)),
    ("priority", "Priority", "picklist", dict(picklist_values=CASE_PRIORITY)),
    ("origin", "Origin", "picklist", dict(picklist_values=CASE_ORIGIN)),
    ("type", "Type", "picklist", dict(picklist_values=CASE_TYPE)),
    ("queue", "Queue", "picklist", dict(picklist_values=CASE_QUEUE)),
    ("sla_due", "SLA due", "datetime", {}),
    ("closed_at", "Closed at", "datetime", {}),
    ("description", "Description", "longtext", {}),
    ("resolution", "Resolution", "longtext", {}),
]
COMMENT_FIELDS = [
    ("name", "Summary", "text", dict(required=True, max_length=255)),
    ("case", "Case", "lookup", dict(lookup="case", required=True)),
    ("body", "Comment", "longtext", {}),
    ("is_public", "Visible to customer", "checkbox", {}),
]
ARTICLE_FIELDS = [
    ("name", "Title", "text", dict(required=True, max_length=255)),
    ("category", "Category", "picklist", dict(picklist_values=["How-to", "Troubleshooting", "Policy", "FAQ"])),
    ("status", "Status", "picklist", dict(picklist_values=["Draft", "Published", "Archived"])),
    ("tags", "Tags", "text", {}),
    ("body", "Article", "longtext", {}),
]

TASK_FIELDS = [
    ("name", "Subject", "text", dict(required=True, max_length=255)),
    ("status", "Status", "picklist", dict(picklist_values=["Not started", "In progress", "Completed", "Deferred"])),
    ("priority", "Priority", "picklist", dict(picklist_values=["Low", "Normal", "High"])),
    ("due_date", "Due date", "date", {}),
    ("account", "Account", "lookup", dict(lookup="account")),
    ("contact", "Contact", "lookup", dict(lookup="contact")),
    ("lead", "Lead", "lookup", dict(lookup="lead")),
    ("opportunity", "Opportunity", "lookup", dict(lookup="opportunity")),
    ("case", "Case", "lookup", dict(lookup="case")),
    ("description", "Description", "longtext", {}),
]
EVENT_FIELDS = [
    ("name", "Subject", "text", dict(required=True, max_length=255)),
    ("type", "Type", "picklist", dict(picklist_values=["Meeting", "Call", "Visit", "Demo", "Other"])),
    ("start", "Starts", "datetime", dict(required=True)),
    ("end", "Ends", "datetime", {}),
    ("location", "Location", "text", {}),
    ("account", "Account", "lookup", dict(lookup="account")),
    ("contact", "Contact", "lookup", dict(lookup="contact")),
    ("lead", "Lead", "lookup", dict(lookup="lead")),
    ("opportunity", "Opportunity", "lookup", dict(lookup="opportunity")),
    ("description", "Description", "longtext", {}),
]
EMAIL_FIELDS = [
    ("name", "Subject", "text", dict(required=True, max_length=255)),
    ("direction", "Direction", "picklist", dict(picklist_values=["Outbound", "Inbound"])),
    ("status", "Status", "picklist", dict(picklist_values=["Queued", "Sent", "Failed", "Received"])),
    ("from_address", "From", "text", {}),
    ("to_address", "To", "text", {}),
    ("sent_at", "Date", "datetime", {}),
    ("account", "Account", "lookup", dict(lookup="account")),
    ("contact", "Contact", "lookup", dict(lookup="contact")),
    ("lead", "Lead", "lookup", dict(lookup="lead")),
    ("opportunity", "Opportunity", "lookup", dict(lookup="opportunity")),
    ("case", "Case", "lookup", dict(lookup="case")),
    ("body", "Message", "longtext", {}),
    ("outbox_id", "Outbox reference", "text", {}),
]
CAMPAIGN_FIELDS = [
    ("name", "Campaign name", "text", dict(required=True, max_length=255)),
    ("type", "Type", "picklist", dict(picklist_values=["Email", "Trade show", "Webinar", "Social media", "Advertising", "Referral", "Other"])),
    ("status", "Status", "picklist", dict(picklist_values=["Planned", "Active", "Completed", "Aborted"])),
    ("start_date", "Start date", "date", {}),
    ("end_date", "End date", "date", {}),
    ("budget", "Budget", "currency", {}),
    ("actual_cost", "Actual cost", "currency", {}),
    ("expected_revenue", "Expected revenue", "currency", {}),
    ("description", "Description", "longtext", {}),
]
CAMPAIGN_MEMBER_FIELDS = [
    ("name", "Member", "text", dict(required=True, max_length=255)),
    ("campaign", "Campaign", "lookup", dict(lookup="campaign", required=True)),
    ("lead", "Lead", "lookup", dict(lookup="lead")),
    ("contact", "Contact", "lookup", dict(lookup="contact")),
    ("status", "Status", "picklist", dict(picklist_values=["Sent", "Responded", "Converted"])),
]


SHIPMENT_FIELDS = [
    ("name", "Shipment title", "text", dict(required=True, max_length=255)),
    ("shipment_number", "Shipment no.", "text", {}),
    ("tracking_code", "Tracking code", "text", {}),
    ("account", "Customer", "lookup", dict(lookup="account")),
    ("mode", "Mode", "picklist", dict(picklist_values=["Sea FCL", "Sea LCL", "Air", "Road", "Rail"])),
    ("direction", "Direction", "picklist", dict(picklist_values=["Import", "Export"])),
    ("status", "Status", "picklist", dict(picklist_values=["Booked", "In transit", "At port", "Customs", "Out for delivery", "Delivered", "On hold", "Cancelled"])),
    ("origin", "Origin", "text", {}),
    ("destination", "Destination", "text", {}),
    ("etd", "ETD", "date", {}),
    ("eta", "ETA", "date", {}),
    ("delivered_date", "Delivered on", "date", {}),
    ("container_no", "Container no.", "text", {}),
    ("bl_number", "B/L or AWB no.", "text", {}),
    ("commodity", "Commodity", "text", {}),
    ("weight_kg", "Weight (kg)", "number", {}),
    ("volume_cbm", "Volume (cbm)", "number", {}),
    ("freight_cost", "Our cost", "currency", {}),
    ("sell_price", "Selling price", "currency", {}),
    ("margin", "Margin", "currency", {}),
    ("last_status", "Last status", "text", {}),
    ("notes", "Notes", "longtext", {}),
]
FREIGHT_QUOTE_FIELDS = [
    ("name", "Quote title", "text", dict(required=True, max_length=255)),
    ("account", "Customer", "lookup", dict(lookup="account")),
    ("mode", "Mode", "picklist", dict(picklist_values=["Sea FCL", "Sea LCL", "Air", "Road", "Rail"])),
    ("origin", "Origin", "text", {}),
    ("destination", "Destination", "text", {}),
    ("commodity", "Commodity", "text", {}),
    ("weight_kg", "Weight (kg)", "number", {}),
    ("volume_cbm", "Volume (cbm)", "number", {}),
    ("cost", "Our cost", "currency", {}),
    ("margin_percent", "Margin %", "percent", {}),
    ("price", "Price to customer", "currency", {}),
    ("valid_until", "Valid until", "date", {}),
    ("status", "Status", "picklist", dict(picklist_values=["Draft", "Sent", "Accepted", "Rejected", "Expired"])),
    ("shipment", "Shipment", "lookup", dict(lookup="shipment")),
]
CUSTOMS_FIELDS = [
    ("name", "Entry / GD no.", "text", dict(required=True, max_length=255)),
    ("shipment", "Shipment", "lookup", dict(lookup="shipment")),
    ("type", "Type", "picklist", dict(picklist_values=["Import", "Export", "Transit"])),
    ("hs_code", "HS code", "text", {}),
    ("declared_value", "Declared value", "currency", {}),
    ("duty_amount", "Duty and taxes", "currency", {}),
    ("status", "Status", "picklist", dict(picklist_values=["Draft", "Filed", "Assessed", "Held", "Cleared"])),
    ("filed_date", "Filed on", "date", {}),
    ("cleared_date", "Cleared on", "date", {}),
    ("notes", "Notes", "longtext", {}),
]
LICENCE_FIELDS = [
    ("name", "Licence / permit", "text", dict(required=True, max_length=255)),
    ("account", "Holder", "lookup", dict(lookup="account")),
    ("type", "Type", "picklist", dict(picklist_values=["Import licence", "Export licence", "Customs broker", "Dangerous goods", "Warehouse", "Other"])),
    ("number", "Number", "text", {}),
    ("issue_date", "Issued", "date", {}),
    ("expiry_date", "Expires", "date", dict(required=True)),
    ("status", "Status", "picklist", dict(picklist_values=["Active", "Suspended", "Expired"])),
]
SHIPMENT_EVENT_FIELDS = [
    ("name", "Milestone", "text", dict(required=True, max_length=255)),
    ("shipment", "Shipment", "lookup", dict(lookup="shipment", required=True)),
    ("event_time", "When", "datetime", {}),
    ("location", "Location", "text", {}),
    ("public", "Show to customer", "checkbox", {}),
]


def _make(tenant_id, using, api, label, plural, fields, columns, sections):
    o, created = ObjectDef.objects.using(using).get_or_create(
        tenant_id=tenant_id, api_name=api,
        defaults=dict(label=label, plural_label=plural, is_standard=True, sharing_model="public_read", name_field="name",
                      list_columns=columns, layout=sections))
    if not created:
        return o
    for i, (fa, fl, ft, extra) in enumerate(fields):
        lookup = None
        if extra.get("lookup"):
            lookup = ObjectDef.objects.using(using).get(tenant_id=tenant_id, api_name=extra["lookup"])
        FieldDef.objects.using(using).create(
            tenant_id=tenant_id, object_def=o, api_name=fa, label=fl, type=ft, is_standard=True, position=i,
            required=extra.get("required", False), max_length=extra.get("max_length"),
            picklist_values=extra.get("picklist_values", []), lookup_object=lookup)
    return o


def seed_standard_objects(tenant_id, using="owner"):
    """Idempotent. Gives the Standard User profile read/create/edit on both objects."""
    with tenant_tx(tenant_id, using=using):
        acc = _make(tenant_id, using, "account", "Account", "Accounts", ACCOUNT_FIELDS,
                    ["name", "industry", "phone", "billing_city", "annual_revenue"],
                    [{"title": "Account information", "fields": ["name", "industry", "website", "phone", "annual_revenue", "employees"]},
                     {"title": "Address", "fields": ["billing_city", "billing_country"]},
                     {"title": "Details", "fields": ["description"]}])
        con = _make(tenant_id, using, "contact", "Contact", "Contacts", CONTACT_FIELDS,
                    ["name", "account", "title", "email", "phone"],
                    [{"title": "Contact information", "fields": ["name", "account", "title", "department"]},
                     {"title": "Reach them", "fields": ["email", "phone"]},
                     {"title": "More", "fields": ["birthdate", "notes"]}])
        prod = _make(tenant_id, using, "product", "Product", "Products", PRODUCT_FIELDS,
                     ["name", "code", "family", "unit_price", "active"],
                     [{"title": "Product", "fields": ["name", "code", "family", "unit_price", "active"]}, {"title": "Details", "fields": ["description"]}])
        opp = _make(tenant_id, using, "opportunity", "Opportunity", "Opportunities", OPP_FIELDS,
                    ["name", "account", "stage", "amount", "close_date"],
                    [{"title": "Deal", "fields": ["name", "account", "contact", "stage", "amount", "probability", "close_date"]},
                     {"title": "More", "fields": ["source", "next_step", "description"]}])
        led = _make(tenant_id, using, "lead", "Lead", "Leads", LEAD_FIELDS,
                    ["name", "company", "status", "source", "estimated_value"],
                    [{"title": "Lead information", "fields": ["name", "company", "title", "status", "source", "industry", "estimated_value"]},
                     {"title": "Reach them", "fields": ["email", "phone"]},
                     {"title": "More", "fields": ["notes", "converted_account", "converted_opportunity"]}])
        quo = _make(tenant_id, using, "quote", "Quote", "Quotes", QUOTE_FIELDS,
                    ["name", "account", "status", "total", "valid_until"],
                    [{"title": "Quote", "fields": ["name", "opportunity", "account", "status", "valid_until"]},
                     {"title": "Pricing", "fields": ["product", "quantity", "unit_price", "discount_percent", "tax_percent", "total"]},
                     {"title": "Terms", "fields": ["terms"]}])
        cas = _make(tenant_id, using, "case", "Case", "Cases", CASE_FIELDS,
                    ["case_number", "name", "account", "status", "priority", "sla_due"],
                    [{"title": "Case", "fields": ["case_number", "name", "account", "contact", "status", "priority", "type", "origin", "queue"]},
                     {"title": "SLA", "fields": ["sla_due", "closed_at"]},
                     {"title": "Details", "fields": ["description", "resolution"]}])
        com = _make(tenant_id, using, "case_comment", "Case comment", "Case comments", COMMENT_FIELDS,
                    ["name", "case", "is_public"],
                    [{"title": "Comment", "fields": ["name", "case", "body", "is_public"]}])
        kb = _make(tenant_id, using, "knowledge_article", "Knowledge article", "Knowledge base", ARTICLE_FIELDS,
                   ["name", "category", "status", "tags"],
                   [{"title": "Article", "fields": ["name", "category", "status", "tags"]}, {"title": "Content", "fields": ["body"]}])
        tsk = _make(tenant_id, using, "task", "Task", "Tasks", TASK_FIELDS,
                    ["name", "status", "priority", "due_date", "account"],
                    [{"title": "Task", "fields": ["name", "status", "priority", "due_date"]},
                     {"title": "Related to", "fields": ["account", "contact", "lead", "opportunity", "case"]},
                     {"title": "Details", "fields": ["description"]}])
        evt = _make(tenant_id, using, "event", "Event", "Events", EVENT_FIELDS,
                    ["name", "type", "start", "end", "location"],
                    [{"title": "Event", "fields": ["name", "type", "start", "end", "location"]},
                     {"title": "Related to", "fields": ["account", "contact", "lead", "opportunity"]},
                     {"title": "Details", "fields": ["description"]}])
        eml = _make(tenant_id, using, "email_message", "Email", "Emails", EMAIL_FIELDS,
                    ["name", "direction", "status", "to_address", "sent_at"],
                    [{"title": "Email", "fields": ["name", "direction", "status", "from_address", "to_address", "sent_at"]},
                     {"title": "Related to", "fields": ["account", "contact", "lead", "opportunity", "case"]},
                     {"title": "Message", "fields": ["body"]}])
        cmp_ = _make(tenant_id, using, "campaign", "Campaign", "Campaigns", CAMPAIGN_FIELDS,
                     ["name", "type", "status", "start_date", "budget", "actual_cost"],
                     [{"title": "Campaign", "fields": ["name", "type", "status", "start_date", "end_date"]},
                      {"title": "Money", "fields": ["budget", "actual_cost", "expected_revenue"]},
                      {"title": "Details", "fields": ["description"]}])
        cmm = _make(tenant_id, using, "campaign_member", "Campaign member", "Campaign members", CAMPAIGN_MEMBER_FIELDS,
                    ["name", "campaign", "status"],
                    [{"title": "Member", "fields": ["name", "campaign", "lead", "contact", "status"]}])
        shp = _make(tenant_id, using, "shipment", "Shipment", "Shipments", SHIPMENT_FIELDS,
                    ["shipment_number", "name", "account", "mode", "status", "origin", "destination", "eta", "margin"],
                    [{"title": "Shipment", "fields": ["name", "shipment_number", "tracking_code", "account", "mode", "direction", "status"]},
                     {"title": "Route", "fields": ["origin", "destination", "etd", "eta", "delivered_date"]},
                     {"title": "Cargo", "fields": ["commodity", "container_no", "bl_number", "weight_kg", "volume_cbm"]},
                     {"title": "Money", "fields": ["freight_cost", "sell_price", "margin"]},
                     {"title": "Notes", "fields": ["notes"]}])
        fq = _make(tenant_id, using, "freight_quote", "Freight quote", "Freight quotes", FREIGHT_QUOTE_FIELDS,
                   ["name", "account", "mode", "origin", "destination", "price", "valid_until", "status"],
                   [{"title": "Quote", "fields": ["name", "account", "status", "valid_until", "shipment"]},
                    {"title": "Route and cargo", "fields": ["mode", "origin", "destination", "commodity", "weight_kg", "volume_cbm"]},
                    {"title": "Price", "fields": ["cost", "margin_percent", "price"]}])
        cus = _make(tenant_id, using, "customs_entry", "Customs entry", "Customs entries", CUSTOMS_FIELDS,
                    ["name", "shipment", "type", "hs_code", "duty_amount", "status"],
                    [{"title": "Entry", "fields": ["name", "shipment", "type", "status", "filed_date", "cleared_date"]},
                     {"title": "Goods and duty", "fields": ["hs_code", "declared_value", "duty_amount"]},
                     {"title": "Notes", "fields": ["notes"]}])
        lic = _make(tenant_id, using, "licence", "Licence", "Licences", LICENCE_FIELDS,
                    ["name", "account", "type", "number", "expiry_date", "status"],
                    [{"title": "Licence", "fields": ["name", "account", "type", "number", "status", "issue_date", "expiry_date"]}])
        sev = _make(tenant_id, using, "shipment_event", "Shipment milestone", "Shipment milestones", SHIPMENT_EVENT_FIELDS,
                    ["name", "shipment", "event_time", "location", "public"],
                    [{"title": "Milestone", "fields": ["name", "shipment", "event_time", "location", "public"]}])
        std = Profile.objects.using(using).filter(tenant_id=tenant_id, name="Standard User").first()
        if std:
            for o in (acc, con, prod, opp, led, quo, cas, com, kb, tsk, evt, eml, cmp_, cmm, shp, fq, cus, lic, sev):
                ObjectPermission.objects.using(using).get_or_create(
                    tenant_id=tenant_id, profile=std, object_def=o,
                    defaults=dict(can_read=True, can_create=True, can_edit=True))
