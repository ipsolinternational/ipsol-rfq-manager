"""Free, explainable rules that create internal review tasks, never offers."""
from hashlib import sha256

import frappe
from frappe.utils import cint, getdate, today

from ipsol_rfq_manager.operations_common import readable


def _key(kind, doctype, name, qualifier):
    return sha256("|".join((kind, doctype, name, str(qualifier or ""))).encode()).hexdigest()


def _assignee(doc):
    candidates = [doc.get("assigned_to"), doc.get("ipsol_sales_owner"), doc.owner]
    for user in candidates:
        if user and user not in ("Administrator", "Guest") and frappe.db.get_value("User", user, "enabled"):
            if frappe.has_permission(doc.doctype, "read", doc=doc, user=user):
                return user
    return None


def _task(doc, kind, qualifier, description, due_date=None):
    user = _assignee(doc)
    if not user:
        return
    key = _key(kind, doc.doctype, doc.name, qualifier)
    frappe.db.get_value(doc.doctype, doc.name, "name", for_update=True)
    if frappe.db.exists("ToDo", {"ipsol_action_key": key}):
        return
    frappe.get_doc(dict(doctype="ToDo", allocated_to=user, description=description,
        reference_type=doc.doctype, reference_name=doc.name, date=due_date or today(),
        status="Open", ipsol_action_key=key)).insert(ignore_permissions=True)


def daily_tasks():
    """Administrator scheduler only; access is checked for each receiving user."""
    if not cint(frappe.conf.get("ipsol_free_automation")):
        return
    from ipsol_rfq_manager.sales_management import daily_reminders
    daily_reminders()
    rules = [
        ("IPSOL Shipment", {"status": ["not in", ["Delivered", "Cancelled"]],
                            "expected_delivery": ["<", today()]}, "delivery-overdue", "expected_delivery",
         "Review the overdue shipment delivery and update ETA/customer commitment."),
        ("Supplier Quotation", {"docstatus": 1, "valid_till": ["<", today()]}, "supplier-validity", "valid_till",
         "Supplier quotation validity expired. Request a revised validity before using the offer."),
        ("Quotation", {"docstatus": 1, "status": ["not in", ["Ordered", "Lost", "Cancelled"]],
                       "ipsol_next_follow_up": ["<=", today()]}, "customer-follow-up", "ipsol_next_follow_up",
         "Review the customer offer and prepare the scheduled follow-up."),
        ("Opportunity", {"status": ["not in", ["Lost", "Closed", "Converted"]],
                         "ipsol_next_follow_up": ["<=", today()]}, "inquiry-follow-up", "ipsol_next_follow_up",
         "Review this inquiry and prepare the scheduled customer or supplier follow-up."),
    ]
    for dt, filters, kind, qualifier, description in rules:
        filters = [[key, *value] if isinstance(value, list) else [key, "=", value]
                   for key, value in filters.items()] + [[qualifier, "is", "set"]]
        start = 0
        while True:
            rows = frappe.get_all(dt, filters=filters, fields=["name"], order_by="name", start=start, page_length=200)
            if not rows:
                break
            for row in rows:
                savepoint = "ipsol_automation_row"
                frappe.db.savepoint(savepoint)
                try:
                    doc = frappe.get_doc(dt, row.name)
                    _task(doc, kind, doc.get(qualifier), description, doc.get(qualifier))
                except Exception:
                    frappe.db.rollback(save_point=savepoint)
                    frappe.log_error(frappe.get_traceback(), "IPSOL rule task " + row.name)
            start += len(rows)


@frappe.whitelist()
def suggest_actions(opportunity):
    from ipsol_rfq_manager.opportunity_procurement import supplier_offers, compare_items
    readable("Opportunity", opportunity)
    data = supplier_offers(opportunity)
    actions = []
    for offer in data["offers"]:
        if offer.docstatus == 0:
            actions.append(dict(kind="Price entry", doctype="Supplier Quotation", name=offer.name,
                                reason="The supplier offer is still a draft.", action="Review attachments, complete prices, and submit."))
        elif offer.get("valid_till") and getdate(offer.valid_till) < getdate(today()):
            actions.append(dict(kind="Validity", doctype="Supplier Quotation", name=offer.name,
                                reason="The supplier's validity date has passed.", action="Request an updated quotation before selecting it."))
    for name in data["rfqs"]:
        rfq = readable("Request for Quotation", name)
        pending = sum(1 for row in rfq.suppliers if row.get("ipsol_dispatch_state") == "Queued"
                      and row.get("ipsol_response_status") not in ("Quotation Received", "No Quote", "No Stock", "Not Our Product", "Do Not Contact"))
        if pending:
            actions.append(dict(kind="Supplier follow-up", doctype=rfq.doctype, name=rfq.name,
                                reason=f"{pending} supplier responses remain open.",
                                action="Review supplier conversations and draft a follow-up for the relevant suppliers."))
    comparison = compare_items(opportunity)
    for row in comparison:
        deviation = row.get("deviation_pct")
        if deviation is not None and abs(float(deviation)) >= 30:
            actions.append(dict(kind="Price deviation", doctype="Supplier Quotation", name=row["quotation"],
                                item_code=row.get("item_code"), reason=f"Price differs by {float(deviation):.1f}% from its comparison group.",
                                action="Clarify specification, unit, currency, quantity, and inclusions before selecting."))
    return dict(actions=actions, requires_review=True, method="Deterministic ERP rules; no external API",
                recommendations=[r for r in comparison if r.get("recommended")])
