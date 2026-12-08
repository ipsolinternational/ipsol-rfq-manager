"""One mapping document per payment term of a Sales Order:

  LC at Sight / LC Usance                  -> Letter of Credit (LC details from the bank)
  CAD (D/P at Sight)                       -> CAD Collection (created automatically on submit)
  100% Advance (TT) / Advance + Balance     -> Advance Payment (created automatically on submit)
  Open Account                             -> none (the invoice's due date is tracked)
"""

import frappe
from frappe.utils import add_days, flt, getdate, nowdate

from ipsol_comms.services.payment_terms import (  # noqa: F401
    AT_READINESS, FULL_ADVANCE, ORDER_LINK, PAYMENT_DOCTYPE, advance_figures)


# ------------------------------------------------------------------ shared
def _order(doc):
    return frappe.get_doc("Sales Order", doc.sales_order) if doc.get("sales_order") else None


def name_by_case(doc, prefix):
    from ipsol_comms.services.cases import opportunity_for
    from ipsol_comms.services.costing import case_revision_name

    so = _order(doc)
    name = None
    if so:
        name, _ = case_revision_name(prefix, doc.doctype, opportunity_for(so))
    if not name:
        from frappe.model.naming import make_autoname
        name = make_autoname(f"{prefix}-.YYYY.-.#####", doc=doc)
    doc.name = name


def fill_from_order(doc):
    so = _order(doc)
    if not so:
        return
    doc.customer = so.customer
    doc.company = so.company
    doc.currency = so.currency
    doc.pi_no = so.get("custom_pi_no")
    doc.po_no = so.get("po_no")
    if so.meta.has_field("trade_file"):
        doc.trade_file = so.get("trade_file")


def link_to_order(doc, field):
    if doc.get("sales_order") and frappe.get_meta("Sales Order").has_field(field):
        if frappe.db.get_value("Sales Order", doc.sales_order, field) != doc.name:
            frappe.db.set_value("Sales Order", doc.sales_order, field, doc.name, update_modified=False)


def validate_cad(doc):
    so = _order(doc)
    if so:
        doc.amount = doc.amount or so.grand_total
        doc.collecting_bank = doc.collecting_bank or so.get("custom_customer_bank")
        doc.bank_contract_no = doc.bank_contract_no or so.get("custom_bank_contract_no")
        doc.bank_contract_date = doc.bank_contract_date or so.get("custom_bank_contract_date")
        doc.consignee = doc.consignee or so.get("custom_consignee")
        doc.notify_party = doc.notify_party or so.get("custom_notify_party")
        doc.drawee = doc.drawee or so.customer_name
        doc.remitting_bank = doc.remitting_bank or so.get("custom_our_bank_account")
    if not doc.documents:
        for name, originals, copies in (("Commercial Invoice", 3, 3), ("Packing List", 3, 3),
                                        ("Bill of Lading / Airway Bill", 3, 0), ("Certificate of Origin", 1, 2),
                                        ("Mill Test Certificate (EN 10204 3.1)", 1, 1)):
            doc.append("documents", {"document": name, "originals": originals, "copies": copies})
    if doc.tenor == "D/A (Acceptance)" and doc.da_days and doc.documents_sent_on and not doc.maturity_date:
        doc.maturity_date = add_days(doc.documents_sent_on, int(doc.da_days))
    if flt(doc.amount_received) and doc.paid_on and doc.status not in ("Cancelled",):
        doc.status = "Paid"
    elif doc.documents_sent_on and doc.status == "Awaiting Shipment":
        doc.status = "Documents Sent to Bank"


def validate_advance(doc):
    so = _order(doc)
    if so:
        doc.order_amount = so.grand_total
        doc.payment_method = so.get("custom_payment_method")
        doc.our_bank_account = doc.our_bank_account or so.get("custom_our_bank_account")
        if doc.is_new() and doc.payment_method in FULL_ADVANCE:
            doc.advance_percent = 100
    if doc.get("payment_method") == AT_READINESS and doc.get("material_ready_on") and not doc.advance_due_date:
        doc.advance_due_date = doc.material_ready_on   # due once the goods are ready
    advance, balance, outstanding, status = advance_figures(
        doc.order_amount, doc.advance_percent, doc.advance_received, doc.balance_received)
    doc.advance_amount, doc.balance_amount, doc.outstanding = advance, balance, outstanding
    if doc.status != "Cancelled":
        doc.status = status
    if balance > 0 and not doc.balance_due:
        doc.balance_due = "Before Shipment"


# ------------------------------------------------- Sales Order integration
def create_for_order(so, method=None):
    """on_submit: CAD Collection / Advance Payment are created automatically."""
    try:
        doctype = PAYMENT_DOCTYPE.get(so.get("custom_payment_method") or "")
        if doctype not in ("CAD Collection", "Advance Payment"):
            return
        if frappe.db.exists(doctype, {"sales_order": so.name}):
            return
        doc = frappe.get_doc({"doctype": doctype, "sales_order": so.name})
        if doctype == "Advance Payment" and so.get("custom_payment_method") != AT_READINESS:
            doc.advance_due_date = add_days(nowdate(), 7)
        doc.flags.ignore_permissions = True
        doc.insert()
        frappe.msgprint(f"{doctype} {doc.name} was created for this order.", indicator="green", alert=True)
    except Exception:
        frappe.log_error(title=f"IPSOL payment document for {so.name} failed")


@frappe.whitelist()
def make_payment_document(sales_order):
    """Open (or create) the payment document that matches the order's payment term."""
    so = frappe.get_doc("Sales Order", sales_order)
    if not frappe.has_permission("Sales Order", "read", doc=so):
        frappe.throw("Not permitted", frappe.PermissionError)
    doctype = PAYMENT_DOCTYPE.get(so.get("custom_payment_method") or "")
    if not doctype:
        frappe.throw("Choose an LC, CAD or Advance payment method on the Sales Order first.")
    existing = frappe.db.get_value(doctype, {"sales_order": so.name}, "name")
    if existing:
        return {"doctype": doctype, "name": existing}
    if doctype == "Letter of Credit":
        return {"doctype": doctype, "name": None}   # LC details come from the bank: the form opens prefilled
    if not frappe.has_permission(doctype, "create"):
        frappe.throw("Not permitted", frappe.PermissionError)
    doc = frappe.get_doc({"doctype": doctype, "sales_order": so.name}).insert()
    return {"doctype": doctype, "name": doc.name}


# ---------------------------------------------------------------- reminders
def daily_payment_reminders():
    """Advance due / overdue and CAD documents unpaid 7 and 14 days after sending."""
    from ipsol_comms.services.quotation import _approvers, _todo

    today = getdate(nowdate())

    def remind(doctype, row, key, text):
        sent = set(filter(None, (row.reminders_sent or "").split(",")))
        if key in sent:
            return
        users = {row.owner, frappe.db.get_value("Sales Order", row.sales_order, "owner")} | set(_approvers())
        for user in filter(None, users):
            _todo(user, frappe._dict(name=row.name), text)
        sent.add(key)
        frappe.db.set_value(doctype, row.name, "reminders_sent", ",".join(sorted(sent)), update_modified=False)

    for row in frappe.get_all("Advance Payment", filters={"status": ["in", ["Awaiting Advance", "Balance Due"]]},
                              fields=["name", "sales_order", "customer", "status", "advance_due_date",
                                      "balance_due_date", "outstanding", "currency", "reminders_sent", "owner"],
                              limit=1000):
        due = row.advance_due_date if row.status == "Awaiting Advance" else row.balance_due_date
        if not due:
            continue
        left = (getdate(due) - today).days
        what = "advance" if row.status == "Awaiting Advance" else "balance"
        if left <= 2:
            key = f"{what}-{'over' if left < 0 else 'due'}"
            remind("Advance Payment", row, key, f"{row.customer}: {what} payment for {row.sales_order} "
                   f"({row.currency} {flt(row.outstanding):,.2f} outstanding) is "
                   f"{'overdue since' if left < 0 else 'due on'} {due}.")
    for row in frappe.get_all("CAD Collection", filters={"status": ["in", ["Documents Sent to Bank",
                                                                             "Accepted by Drawee"]]},
                              fields=["name", "sales_order", "customer", "documents_sent_on", "maturity_date",
                                      "reminders_sent", "owner"], limit=1000):
        if not row.documents_sent_on:
            continue
        age = (today - getdate(row.documents_sent_on)).days
        for days in (7, 14):
            if age >= days:
                remind("CAD Collection", row, f"unpaid{days}",
                       f"CAD {row.name} ({row.customer}): documents sent {age} days ago and not paid yet - "
                       f"follow up with the collecting bank.")
    frappe.db.commit()
