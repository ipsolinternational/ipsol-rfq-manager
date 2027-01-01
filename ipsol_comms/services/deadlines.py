"""Quotation deadline countdown, quote counter and validity tracker (free, runs on the server).

Every open case with an internal due date (custom_customer_quotation_deadline) is watched:
  72 h before: fewer than 4 supplier quotations -> top-up request for the RFQ job + a check for Ahmad
  30 h before: no quotation drafted yet          -> check 'quotation due tomorrow'
  due day / overdue: no quotation submitted       -> red check
Validity: supplier quotations and our own quotations expiring within 5 days.
"""

import frappe
from frappe.utils import add_days, get_datetime, getdate, now_datetime, nowdate

from ipsol_comms.services.agent import ask

OPEN_CASE = ("New Inquiry", "Under Review", "Under RFQ", "Quotations Receiving", "Comparison Ready", "Awaiting Approval")
MIN_QUOTES = 4


def quote_count(opportunity):
    rfqs = frappe.get_all("Request for Quotation", filters={"opportunity": opportunity, "docstatus": 1}, pluck="name")
    if not rfqs:
        return 0, 0
    rows = frappe.get_all("Request for Quotation Supplier", filters={"parent": ["in", rfqs]},
                          fields=["custom_ipsol_response_status"], limit_page_length=0)
    got = sum(1 for r in rows if r.custom_ipsol_response_status == "Quotation Received")
    return got, len(rows)


def stage(hours_left):
    """Which alert a case needs now. Pure, so it can be tested."""
    if hours_left is None:
        return None
    if hours_left < 0:
        return "overdue"
    if hours_left <= 10:
        return "today"
    if hours_left <= 30:
        return "tomorrow"
    if hours_left <= 72:
        return "quotes"
    return None


def countdown():
    now = now_datetime()
    cases = frappe.get_all("Opportunity", filters={"status": "Open", "custom_customer_quotation_deadline": ["is", "set"],
                                                    "custom_customer_quotation_deadline": ["between", [add_days(now, -2), add_days(now, 4)]]},
                           fields=["name", "customer_name", "title", "custom_customer_quotation_deadline",
                                   "custom_case_status"], limit_page_length=500)
    for o in cases:
        try:
            if o.custom_case_status and o.custom_case_status not in OPEN_CASE:
                continue
            if frappe.db.exists("Quotation", {"opportunity": o.name, "docstatus": 1}):
                continue
            due = get_datetime(o.custom_customer_quotation_deadline)
            hours = (due - now).total_seconds() / 3600
            st = stage(hours)
            if not st:
                continue
            got, invited = quote_count(o.name)
            draft = frappe.db.exists("Quotation", {"opportunity": o.name, "docstatus": 0})
            when = due.strftime("%d %b %Y %H:%M")
            who = o.customer_name or o.title
            if st in ("quotes", "tomorrow") and got < MIN_QUOTES:
                if not frappe.db.exists("Comment", {"reference_doctype": "Opportunity", "reference_name": o.name,
                                                    "content": ["like", "CLAUDE-TOPUP-NEEDED%"]}):
                    frappe.get_doc({"doctype": "Comment", "comment_type": "Comment", "reference_doctype": "Opportunity",
                                    "reference_name": o.name,
                                    "content": f"CLAUDE-TOPUP-NEEDED: only {got} of {invited} suppliers quoted; due {when}"}
                                   ).insert(ignore_permissions=True)
                ask(f"Only {got} supplier quotes - {o.name}", f"{who}: internal due date {when}. {got} quotations "
                    f"received from {invited} invited suppliers. The RFQ job will invite more suppliers now.",
                    "Check", o.name, "Opportunity", o.name,
                    "If the customer deadline cannot be met, ask the customer for an extension.")
            if st == "tomorrow" and not draft:
                ask(f"Quotation due tomorrow - {o.name}", f"{who}: internal due date {when}. No quotation drafted yet "
                    f"({got} supplier quotes). The evaluation runs at 9:55; check the costing and prepare the offer.",
                    "Check", o.name, "Opportunity", o.name)
            if st == "today":
                ask(f"DUE TODAY - {o.name}", f"{who}: the quotation is due today ({when}) and is not approved yet.",
                    "Approval", o.name, "Quotation" if draft else "Opportunity", draft or o.name)
            if st == "overdue":
                ask(f"OVERDUE - {o.name}", f"{who}: the internal due date {when} has passed without a quotation.",
                    "Question", o.name, "Opportunity", o.name, "Ask the customer for an extension, or mark the case Lost.")
        except Exception:
            frappe.log_error(title=f"IPSOL deadline countdown {o.name}")
    frappe.db.commit()


def validity():
    """Switched off (owner, 2-Jan-2027): no validity questions. Supplier and customer
    quotations are revalidated at the time of PO issuance (orders step)."""
    return


def _validity_questions_old():
    today = getdate(nowdate())
    soon = add_days(today, 5)
    meta = frappe.get_meta("Supplier Quotation")
    if meta.has_field("valid_till"):
        fields = ["name", "supplier_name", "valid_till"] + (["opportunity"] if meta.has_field("opportunity") else [])
        for sq in frappe.get_all("Supplier Quotation", filters={"docstatus": ["<", 2], "valid_till": ["between", [today, soon]]},
                                 fields=fields, limit_page_length=500):
            case = sq.get("opportunity")
            if case and frappe.db.get_value("Opportunity", case, "status") != "Open":
                continue
            ask(f"Supplier quote expires {sq.valid_till} - {sq.name}",
                f"{sq.supplier_name}: offer valid until {sq.valid_till}. If the customer order may come later, ask the "
                f"supplier to extend the validity.", "Check", case, "Supplier Quotation", sq.name,
                "Ask the supplier to revalidate the offer for 30 days.")
    for q in frappe.get_all("Quotation", filters={"docstatus": 1, "status": ["in", ["Open", "Replied"]],
                                                   "valid_till": ["between", [today, soon]]},
                            fields=["name", "customer_name", "valid_till", "opportunity"], limit_page_length=500):
        ask(f"Our offer expires {q.valid_till} - {q.name}",
            f"{q.customer_name}: our quotation is valid until {q.valid_till} and no order yet. Check the supplier "
            f"validities before extending.", "Question", q.opportunity, "Quotation", q.name,
            "Send a follow-up offering a validity extension.")
    frappe.db.commit()
