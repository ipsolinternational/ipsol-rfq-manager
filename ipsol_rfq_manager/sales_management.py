"""Sales and procurement discussion tracking with reviewed draft actions."""
from html import escape

import frappe
from frappe.utils import cint, getdate, now_datetime, today

from ipsol_rfq_manager.operations_common import (
    check_company, check_user, company_query, opportunity_for, readable,
)
from ipsol_rfq_manager.operations_domain import normalize_reference, number

REFERENCES = {
    "Lead", "Opportunity", "Quotation", "Sales Order", "Request for Quotation",
    "Supplier Quotation", "Purchase Order", "IPSOL Shipment",
}
ACTIVITIES = {
    "Acknowledgement", "Technical Clarification", "Supplier Negotiation", "Customer Negotiation",
    "Follow Up", "Customer Target", "Competitor Offer", "Offer Submission", "Acceptance",
    "Lost Reason", "Supplier Revision",
}


def reference(doctype, name, permission="read"):
    if doctype not in REFERENCES:
        frappe.throw("This document type does not support a sales activity.")
    return readable(doctype, name, permission)


def has_permission(doc, user=None, ptype=None):
    if not doc.get("reference_doctype") or not doc.get("reference_name"):
        return ptype == "create"
    allowed = bool(
        frappe.has_permission("Company", "read", doc=doc.get("company"), user=user)
        and doc.reference_doctype in REFERENCES
        and frappe.has_permission(doc.reference_doctype, "read", doc=doc.reference_name, user=user)
    )
    return allowed


def permission_query_conditions(user=None):
    conditions = []
    for dt in sorted(REFERENCES):
        if not frappe.db.exists("DocType", dt) or not frappe.has_permission(dt, "read", user=user):
            continue
        names = frappe.get_list(dt, pluck="name", limit_page_length=0, user=user)
        if names:
            conditions.append("(reference_doctype=%s and reference_name in (%s))" % (
                frappe.db.escape(dt), ",".join(frappe.db.escape(n) for n in names)))
    return "(%s) and (%s)" % (company_query(user=user), " or ".join(conditions) or "1=0")


def validate(doc, method=None):
    source = reference(doc.reference_doctype, doc.reference_name)
    company = source.get("company") or doc.company
    if company != doc.company:
        frappe.throw("Activity company must match its source document.")
    check_company(company)
    check_user(doc.assigned_to, company)
    if not frappe.has_permission(source.doctype, "read", doc=source, user=doc.assigned_to):
        frappe.throw("The assigned user cannot read the source document.")
    if not frappe.has_permission("IPSOL Sales Activity", "read", doc=doc, user=doc.assigned_to):
        frappe.throw("The assigned user needs a role that can read sales activities.")
    if doc.activity_type not in ACTIVITIES or doc.status not in ("Open", "Completed", "Cancelled"):
        frappe.throw("Invalid activity or status.")
    doc.opportunity = opportunity_for(source)
    if doc.quotation:
        quote = readable("Quotation", doc.quotation)
        if quote.company != company or (doc.opportunity and quote.opportunity != doc.opportunity):
            frappe.throw("The customer quotation must belong to the same company and opportunity.")
    if doc.get("party"):
        if doc.party_type not in ("Customer", "Lead", "Supplier"):
            frappe.throw("Select a supported party type.")
        readable(doc.party_type, doc.party)
        expected = source.get("supplier") if doc.party_type == "Supplier" else source.get("customer")
        if source.doctype in ("Opportunity", "Quotation") and source.get("party_name"):
            expected = source.party_name if source.get("opportunity_from", source.get("quotation_to")) == doc.party_type else None
        if expected and doc.party != expected:
            frappe.throw("Activity party does not match its source document.")
        if source.doctype == "Request for Quotation" and doc.party_type == "Supplier":
            if doc.party not in {r.supplier for r in source.suppliers}:
                frappe.throw("This supplier is not part of the RFQ.")
    try:
        for key in ("target_price", "competitor_price", "negotiated_price"):
            number(doc.get(key), key.replace("_", " ").title())
    except ValueError as exc:
        frappe.throw(str(exc))
    if any(doc.get(k) for k in ("target_price", "competitor_price", "negotiated_price")) and not doc.currency:
        frappe.throw("Choose a currency for commercial amounts.")
    if doc.activity_type == "Lost Reason" and not (doc.reason or "").strip():
        frappe.throw("Enter the lost reason.")
    if doc.activity_type == "Acceptance" and not doc.quotation:
        frappe.throw("Link the quotation accepted by the customer.")
    if doc.activity_type == "Acceptance" and frappe.db.get_value("Quotation", doc.quotation, "docstatus") != 1:
        frappe.throw("Acceptance must refer to a submitted customer quotation.")
    if doc.status == "Completed" and doc.activity_type in ("Acceptance", "Lost Reason", "Offer Submission", "Customer Negotiation"):
        if doc.quotation:
            readable("Quotation", doc.quotation, "write")
        elif source.doctype in ("Opportunity", "Quotation"):
            source.check_permission("write")
    if not (doc.subject or "").strip():
        frappe.throw("Enter an activity subject.")
    before = doc.get_doc_before_save()
    if before and before.status in ("Completed", "Cancelled") and doc.status != before.status:
        frappe.throw("Create a new follow-up to reopen a completed or cancelled activity.")
    if doc.status == "Completed" and not doc.completed_on:
        doc.completed_on = now_datetime()
    if doc.status == "Open":
        doc.completed_on = None


def on_update(doc, method=None):
    if doc.status != "Open" and doc.get("reminder_todo"):
        todo = frappe.get_doc("ToDo", doc.reminder_todo)
        if todo.reference_type == doc.doctype and todo.reference_name == doc.name and todo.status == "Open":
            todo.db_set("status", "Closed" if doc.status == "Completed" else "Cancelled", update_modified=False)
    before = doc.get_doc_before_save()
    if doc.status == "Completed" and (not before or before.status != "Completed"):
        stage = {"Acceptance": "Accepted", "Lost Reason": "Lost", "Offer Submission": "Sent to Customer",
                 "Customer Negotiation": "Negotiating"}.get(doc.activity_type)
        dt, name = ("Quotation", doc.quotation) if doc.quotation else (doc.reference_doctype, doc.reference_name)
        if stage and dt in ("Opportunity", "Quotation"):
            target = readable(dt, name, "write")
            target.db_set("ipsol_offer_stage", stage, update_modified=False)
            target.add_comment("Info", "Sales stage %s recorded by activity %s." % (stage, doc.name))


@frappe.whitelist()
def create_activity(doctype, name, values):
    source = reference(doctype, name)
    values = frappe.parse_json(values) if isinstance(values, str) else values
    if not isinstance(values, dict):
        frappe.throw("Activity details must be an object.")
    allowed = {
        "company", "activity_type", "assigned_to", "due_date", "subject", "description",
        "party_type", "party", "quotation", "currency", "target_price", "competitor",
        "competitor_price", "negotiated_price", "reason", "attachment", "status",
    }
    data = {k: v for k, v in values.items() if k in allowed}
    data.update(doctype="IPSOL Sales Activity", reference_doctype=doctype, reference_name=name)
    data["company"] = source.get("company") or data.get("company")
    data.setdefault("assigned_to", frappe.session.user)
    data.setdefault("status", "Open")
    data.setdefault("currency", source.get("currency"))
    doc = frappe.get_doc(data).insert()
    return doc.as_dict()


@frappe.whitelist()
def complete_activity(name, reason=None):
    doc = readable("IPSOL Sales Activity", name, "write")
    if doc.status != "Open":
        return doc.as_dict()
    doc.status = "Completed"
    if reason:
        doc.reason = reason
    doc.save()
    return doc.as_dict()


def _reference_value(doc):
    for field in ("custom_customer_rfq_number", "customer_rfq_number", "custom_customer_rfq_no"):
        if doc.get(field):
            return doc.get(field)
    return None


@frappe.whitelist()
def duplicate_inquiries(opportunity):
    doc = readable("Opportunity", opportunity)
    ref = _reference_value(doc)
    if not ref or not doc.get("party_name"):
        return {"reference": ref, "candidates": []}
    fields = ["name", "status", "transaction_date", "party_name", "company"]
    reference_fields = [f for f in ("custom_customer_rfq_number", "customer_rfq_number", "custom_customer_rfq_no")
                        if doc.meta.has_field(f)]
    rows = frappe.get_list("Opportunity", filters={"company": doc.company, "party_name": doc.party_name,
                           "opportunity_from": doc.opportunity_from, "name": ["!=", doc.name]},
                           fields=fields + reference_fields, limit_page_length=0)
    candidates = [r for r in rows if any(normalize_reference(r.get(f)) == normalize_reference(ref) for f in reference_fields)]
    return {"reference": ref, "candidates": candidates, "match": "Exact normalized customer RFQ and same company/party"}


@frappe.whitelist()
def workspace(doctype, name):
    source = reference(doctype, name)
    opportunity = opportunity_for(source)
    filters = {"opportunity": opportunity} if opportunity else {
        "reference_doctype": doctype, "reference_name": name}
    activities = frappe.get_list("IPSOL Sales Activity", filters=filters,
        fields=["name", "activity_type", "subject", "status", "due_date", "assigned_to", "party_type", "party",
                "quotation", "currency", "target_price", "competitor_price", "negotiated_price", "reference_doctype", "reference_name"],
        order_by="creation desc", limit_page_length=200)
    # Do not expose content from a source the current user cannot read.
    activities = [r for r in activities if frappe.has_permission(r.reference_doctype, "read", doc=r.reference_name)]
    offers = []
    if opportunity and frappe.has_permission("Quotation", "read"):
        offers = frappe.get_list("Quotation", filters={"opportunity": opportunity, "docstatus": ["<", 2]},
            fields=["name", "docstatus", "status", "currency", "grand_total", "valid_till", "ipsol_offer_stage", "ipsol_revision_of"],
            order_by="creation desc", limit_page_length=100)
    customer = source.get("customer")
    if source.doctype in ("Opportunity", "Quotation"):
        kind = source.get("opportunity_from") or source.get("quotation_to")
        customer = source.get("party_name") if kind == "Customer" else None
    history = customer_history(customer, source.get("company")) if customer else {}
    return dict(activities=activities, quotations=offers, opportunity=opportunity,
                customer_history=history, company=source.get("company"),
                duplicates=duplicate_inquiries(opportunity) if opportunity else {"candidates": []})


@frappe.whitelist()
def customer_history(customer, company):
    party = readable("Customer", customer)
    check_company(company)
    result = {"customer": party.name, "payment_terms": party.get("payment_terms"), "orders": [], "invoices": []}
    for dt, key in (("Sales Order", "orders"), ("Sales Invoice", "invoices")):
        if frappe.has_permission(dt, "read"):
            date_field = "transaction_date" if dt == "Sales Order" else "posting_date"
            result[key] = frappe.get_list(dt, filters={"customer": customer, "company": company, "docstatus": 1},
                fields=["name", date_field, "currency", "grand_total", "status"],
                order_by=date_field + " desc", limit_page_length=50)
    return result


@frappe.whitelist()
def acknowledgement_draft(opportunity):
    doc = readable("Opportunity", opportunity)
    ref = _reference_value(doc) or doc.name
    recipient = doc.get("contact_email") or doc.get("email_id")
    return dict(subject="Acknowledgement: " + ref, recipients=recipient or "", company=doc.company,
                message="<p>Dear Customer,</p><p>Thank you for your enquiry <strong>%s</strong>. "
                        "We are reviewing the specifications and will contact you if clarification is needed.</p>"
                        "<p>We will provide our offer once the technical and commercial review is complete.</p>" % escape(ref),
                reference_doctype="Opportunity", reference_name=doc.name, requires_review=True)


@frappe.whitelist()
def revise_quotation(quotation, reason):
    source = readable("Quotation", quotation)
    if source.docstatus == 2 or not (reason or "").strip():
        frappe.throw("Choose an active quotation and enter a revision reason.")
    if not source.get("opportunity"):
        frappe.throw("Link the quotation to its opportunity before creating a revision.")
    readable("Opportunity", source.opportunity)
    if source.get("ipsol_costing"):
        frappe.throw("Use Compare, Cost and Create Offer with Previous Costing selected. A sourced offer revision requires a new protected costing and approval review.")
    # Native amendment remains available for cancelled quotes. This is a new
    # alternative commercial offer so the earlier submitted offer stays audited.
    doc = frappe.copy_doc(source)
    doc.docstatus = 0
    doc.status = "Draft"
    doc.amended_from = None
    doc.ipsol_revision_of = source.name
    doc.ipsol_revision_reason = reason.strip()
    doc.ipsol_offer_stage = "Preparing"
    # Unsourced native offers have no confidential snapshot. Never copy a
    # stale approval marker into a new independent commercial offer.
    for key in ("ipsol_costing", "ipsol_costing_approval"):
        if doc.meta.has_field(key):
            doc.set(key, None)
    doc.insert()
    doc.add_comment("Info", "Alternative offer revision of %s: %s" % (source.name, reason.strip()))
    return doc.as_dict()


def quotation_submitted(doc, method=None):
    if doc.get("opportunity") and doc.meta.has_field("ipsol_offer_stage"):
        doc.db_set("ipsol_offer_stage", "Internally Submitted", update_modified=False)


def daily_reminders():
    """Create one internal ToDo per due activity; never email external parties."""
    if not cint(frappe.conf.get("ipsol_free_automation")):
        return
    start = 0
    while True:
        rows = frappe.get_all("IPSOL Sales Activity", filters=[["status", "=", "Open"],
                             ["due_date", "is", "set"], ["due_date", "<=", today()]],
                             fields=["name"], order_by="name", start=start, page_length=200)
        if not rows:
            break
        for row in rows:
            frappe.db.savepoint("ipsol_activity_reminder")
            try:
                _ensure_reminder(row.name)
            except Exception:
                frappe.db.rollback(save_point="ipsol_activity_reminder")
                frappe.log_error(frappe.get_traceback(), "IPSOL activity reminder " + row.name)
        start += len(rows)


def _ensure_reminder(name):
    frappe.db.get_value("IPSOL Sales Activity", name, "name", for_update=True)
    doc = frappe.get_doc("IPSOL Sales Activity", name)
    if doc.status != "Open" or not doc.due_date or getdate(doc.due_date) > getdate(today()):
        return
    if not frappe.db.get_value("User", doc.assigned_to, "enabled") or not frappe.has_permission("IPSOL Sales Activity", "read", doc=doc, user=doc.assigned_to):
        return
    existing = frappe.db.get_value("ToDo", {"reference_type": doc.doctype, "reference_name": doc.name,
                                            "allocated_to": doc.assigned_to, "status": "Open"}, "name")
    if not existing:
        existing = frappe.get_doc(dict(doctype="ToDo", allocated_to=doc.assigned_to,
            assigned_by=doc.owner, description=escape(doc.subject), date=doc.due_date,
            reference_type=doc.doctype, reference_name=doc.name, status="Open")).insert(ignore_permissions=True).name
    doc.db_set("reminder_todo", existing, update_modified=False)


@frappe.whitelist()
def item_options(doctype, name):
    """Native stock and approved alternative records; no assumed substitution."""
    if doctype not in ("Opportunity", "Quotation", "Sales Order"):
        frappe.throw("Open item options from an opportunity, quotation or sales order.")
    doc = readable(doctype, name)
    check_company(doc.company)
    item_codes = sorted({r.item_code for r in doc.get("items", []) if r.get("item_code")})
    items = frappe.get_list("Item", filters={"name": ["in", item_codes]},
        fields=["name", "item_name", "stock_uom", "lead_time_days", "disabled"], limit_page_length=0) if item_codes else []
    visible = {r.name for r in items}
    alternatives = []
    if visible and frappe.has_permission("Item Alternative", "read"):
        forward = frappe.get_list("Item Alternative", filters={"item_code": ["in", sorted(visible)]},
            fields=["item_code", "alternative_item_code", "two_way"], limit_page_length=0)
        reverse = frappe.get_list("Item Alternative", filters={"alternative_item_code": ["in", sorted(visible)], "two_way": 1},
            fields=["item_code", "alternative_item_code", "two_way"], limit_page_length=0)
        alternatives = forward + [dict(item_code=r.alternative_item_code, alternative_item_code=r.item_code, two_way=1) for r in reverse]
        alternatives = [r for r in alternatives if frappe.has_permission("Item", "read", doc=r.get("alternative_item_code"))]
    stock = []
    can_stock = frappe.has_permission("Bin", "read") and frappe.has_permission("Warehouse", "read")
    if visible and can_stock:
        warehouses = frappe.get_list("Warehouse", filters={"company": doc.company, "is_group": 0, "disabled": 0},
                                     pluck="name", limit_page_length=0)
        if warehouses:
            stock = frappe.get_list("Bin", filters={"item_code": ["in", sorted(visible)], "warehouse": ["in", warehouses]},
                fields=["item_code", "warehouse", "stock_uom", "actual_qty", "projected_qty", "ordered_qty", "reserved_qty"],
                limit_page_length=0)
    return dict(items=items, alternatives=alternatives, stock=stock, stock_access=bool(can_stock),
                note="Quantities use stock UOM; projected stock is not a delivery promise. Alternatives require technical and customer approval.")
