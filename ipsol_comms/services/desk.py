"""IPSOL Desk: one live home screen with every app, its counts and the open Agent Questions.

Counts respect each user's permissions: a doctype the user cannot read returns no count,
and the page hides that app. The page refreshes itself when a watched document changes
(realtime event "ipsol_desk_refresh") and every 60 seconds.
"""

import frappe
from frappe.utils import add_days, today

CAP = 1000
MANAGERS = {"Administrator", "ahmad.ali@ipsol-intl.com"}


def _count(doctype, filters, company=None):
    if not frappe.db.table_exists(doctype) or not frappe.has_permission(doctype, "read"):
        return None
    filters = list(filters)
    if company and frappe.get_meta(doctype).has_field("company"):
        filters.append(["company", "=", company])
    try:
        return len(frappe.get_list(doctype, filters=filters, pluck="name", limit_page_length=CAP))
    except Exception:
        frappe.log_error(title=f"IPSOL Desk count failed: {doctype}")
        return None


OPEN_FOR_OFFERS = ("Under RFQ", "Quotations Receiving", "Comparison Ready")


def _pending_quotation_count(company=None):
    if not frappe.has_permission("Quotation", "read"):
        return None
    from ipsol_comms.services.actions import pending_quotations
    return len(pending_quotations({"company": company} if company else None, as_user=True))


def _offers_waiting(company=None):
    """Draft supplier offers on cases that are still collecting or comparing offers."""
    if not frappe.has_permission("Supplier Quotation", "read"):
        return None
    cases = frappe.get_all("Opportunity", filters={"custom_case_status": ["in", OPEN_FOR_OFFERS]}, pluck="name")
    if not cases:
        return 0
    return _count("Supplier Quotation", [["docstatus", "=", 0], ["opportunity", "in", cases]], company)


def _questions():
    if not frappe.db.table_exists("IPSOL Agent Question"):
        return []
    filters = {"status": "Open"}
    if frappe.session.user not in MANAGERS:
        filters["assigned_to"] = frappe.session.user
    if not frappe.has_permission("IPSOL Agent Question", "read"):
        return []
    rows = frappe.get_list("IPSOL Agent Question", filters=filters,
        fields=["name", "kind", "subject", "question", "suggested_answer", "case",
                "reference_doctype", "reference_name", "creation"],
        order_by="creation asc", limit_page_length=60)
    rank = {"Approval": 0, "Question": 1, "Check": 2}
    return sorted(rows, key=lambda r: rank.get(r.kind, 3))


@frappe.whitelist()
def summary(company=None):
    t = today()
    week = add_days(t, -14)
    counts = {
        "questions": _count("IPSOL Agent Question", [["status", "=", "Open"]] + (
            [] if frappe.session.user in MANAGERS else [["assigned_to", "=", frappe.session.user]])),
        "approvals": _count("IPSOL Agent Question", [["status", "=", "Open"], ["kind", "=", "Approval"]] + (
            [] if frappe.session.user in MANAGERS else [["assigned_to", "=", frappe.session.user]])),
        "opportunities": _count("Opportunity", [["status", "=", "Open"]], company),
        "quotations_draft": _pending_quotation_count(company),
        "sales_orders_open": _count("Sales Order", [["docstatus", "=", 1], ["status", "in",
            ["To Deliver and Bill", "To Deliver", "To Bill"]]], company),
        "rfqs_draft": _count("Request for Quotation", [["docstatus", "=", 0]], company),
        "supplier_quotations_draft": _offers_waiting(company),
        "pos_to_receive": _count("Purchase Order", [["docstatus", "=", 1], ["status", "in",
            ["To Receive and Bill", "To Receive"]]], company),
        "email_queue": _count("IPSOL Email Delivery", [["state", "in", ["Pending", "Error"]]], company),
        "unread_emails": _count("Communication", [["sent_or_received", "=", "Received"],
            ["communication_type", "=", "Communication"], ["seen", "=", 0], ["creation", ">=", week]]),
        "invoices_overdue": _count("Sales Invoice", [["docstatus", "=", 1], ["outstanding_amount", ">", 0],
            ["due_date", "<", t]], company),
        "bills_unpaid": _count("Purchase Invoice", [["docstatus", "=", 1], ["outstanding_amount", ">", 0]], company),
        "expense_draft": _count("Expense Claim", [["docstatus", "=", 0]], company),
        "lc_open": _count("Letter of Credit", [["docstatus", "<", 2]], company),
    }
    urgent = None
    try:
        from ipsol_comms.services.actions import badge
        urgent = badge().get("urgent")
    except Exception:
        pass
    counts["urgent"] = urgent
    companies = frappe.get_list("Company", pluck="name", limit_page_length=20) \
        if frappe.has_permission("Company", "read") else []
    return {"counts": {k: v for k, v in counts.items() if v is not None},
            "questions": _questions(), "companies": companies,
            "user": frappe.utils.get_fullname(frappe.session.user)}


@frappe.whitelist(methods=["POST"])
def answer_question(name, answer, apply_in_future=0):
    """Answer an Agent Question straight from the desk (the form's own rules apply)."""
    answer = (answer or "").strip()
    if not answer:
        frappe.throw("Write an answer first.")
    doc = frappe.get_doc("IPSOL Agent Question", name)
    doc.check_permission("write")
    if doc.status != "Open":
        frappe.throw("This question was already answered.")
    doc.answer = answer
    doc.apply_in_future = frappe.utils.cint(apply_in_future)
    doc.save()
    return {"name": doc.name, "status": doc.status}


def notify(doc, method=None):
    """doc_events hook: tell open desks that something they count has changed."""
    frappe.publish_realtime("ipsol_desk_refresh", {"doctype": doc.doctype}, after_commit=True)


def refresh_case_statuses():
    """Housekeeping: work every open case's status out again from its documents
    (quotations, orders, shipments, invoices, payments). Sends no email."""
    from ipsol_comms.services.cases import recompute
    changed = 0
    for name in frappe.get_all("Opportunity", filters={"custom_case_status": ["not in", ["Closed - Paid", "Lost",
                                                                                      "Dropped / No Bid"]]},
                               pluck="name", limit_page_length=0):
        try:
            before = frappe.db.get_value("Opportunity", name, "custom_case_status")
            if recompute(name, source=("Opportunity", name), note="Housekeeping") != before:
                changed += 1
            frappe.db.commit()
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title=f"IPSOL housekeeping failed for {name}")
    return changed


@frappe.whitelist(methods=["POST"])
def housekeeping():
    frappe.only_for("System Manager")
    frappe.enqueue("ipsol_comms.services.desk.refresh_case_statuses", queue="long", timeout=3000)
    return {"queued": True}
