"""Quick Payment: one simple screen for the clerk.

  Receive from Customer  -> against a Sales Order (advance) or Sales Invoice
  Pay Supplier           -> against a Purchase Order (advance) or Purchase Invoice

On submit it creates and submits ERPNext's Payment Entry (allocation, exchange
rates and bank charges handled there). Every Payment Entry - from here or made
directly - then updates the order's Advance Payment / CAD Collection / Indent
records, so tracking never needs a second entry.
"""

import frappe
from frappe.utils import flt, getdate, nowdate

AGAINST = {
    "Receive from Customer": ("Sales Order", "Sales Invoice"),
    "Pay Supplier": ("Purchase Order", "Purchase Invoice"),
}
PARTY_FIELD = {"Sales Order": "customer", "Sales Invoice": "customer",
               "Purchase Order": "supplier", "Purchase Invoice": "supplier"}


def _outstanding(doctype, name):
    doc = frappe.get_doc(doctype, name)
    if doctype in ("Sales Invoice", "Purchase Invoice"):
        return flt(doc.outstanding_amount), doc.currency
    paid = flt(doc.get("advance_paid"))
    return max(flt(doc.grand_total) - paid, 0), doc.currency


@frappe.whitelist()
def against_details(doctype, name):
    """What the clerk sees after picking the order / invoice."""
    doc = frappe.get_doc(doctype, name)
    if not frappe.has_permission(doctype, "read", doc=doc):
        frappe.throw("Not permitted", frappe.PermissionError)
    outstanding, currency = _outstanding(doctype, name)
    party = doc.get(PARTY_FIELD[doctype])
    case_no = doc.get("trade_file") if doc.meta.has_field("trade_file") else None
    return {"company": doc.company, "party": party, "currency": currency, "outstanding": outstanding,
            "grand_total": flt(doc.grand_total), "case_no": case_no,
            "label": f"{doctype} {name} - {party} - {currency} {outstanding:,.2f} outstanding"}


def quick_validate(doc):
    allowed = AGAINST.get(doc.payment_type)
    if not allowed or doc.against_doctype not in allowed:
        frappe.throw(f"For '{doc.payment_type}' choose one of: {', '.join(allowed or [])}.")
    details = against_details(doc.against_doctype, doc.against_name)
    if doc.against_doctype in ("Sales Order", "Purchase Order") and \
            frappe.db.get_value(doc.against_doctype, doc.against_name, "docstatus") != 1:
        frappe.throw("The order must be submitted before a payment is recorded against it.")
    doc.company = details["company"]
    doc.party = details["party"]
    doc.party_currency = details["currency"]
    doc.outstanding = details["outstanding"]
    doc.trade_file = details["case_no"]
    doc.account_currency = frappe.db.get_value("Account", doc.bank_account, "account_currency")
    if flt(doc.amount) <= 0:
        frappe.throw("Enter the amount received / paid.")
    if doc.account_currency == doc.party_currency and flt(doc.amount) > flt(doc.outstanding) + 0.01 \
            and doc.against_doctype.endswith("Invoice"):
        frappe.msgprint(f"The amount is more than the outstanding {doc.party_currency} {doc.outstanding:,.2f}; "
                        "the extra is kept as an advance.", indicator="orange", alert=True)


def quick_submit(doc):
    from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

    charges = flt(doc.bank_charges) if doc.payment_type == "Receive from Customer" else 0
    # The customer is credited with the gross amount; the bank receives it less charges.
    party_amount = flt(doc.amount) + charges if doc.account_currency == doc.party_currency else None
    pe = get_payment_entry(doc.against_doctype, doc.against_name, party_amount=party_amount,
                           bank_account=doc.bank_account, bank_amount=flt(doc.amount))
    pe.posting_date = doc.posting_date
    pe.reference_no = doc.reference_no or doc.name
    pe.reference_date = doc.reference_date or doc.posting_date
    pe.remarks = f"{doc.payment_type}: {doc.remarks or ''} (Quick Payment {doc.name})"[:500]
    if pe.meta.has_field("custom_remarks"):
        pe.custom_remarks = 1
    if charges:
        account = frappe.db.get_value("Account", {"account_name": "Bank Transfer Charges - International",
                                                  "company": doc.company}, "name") or \
            frappe.db.get_value("Account", {"account_name": "Bank Charges", "company": doc.company}, "name")
        cost_center = frappe.get_cached_value("Company", doc.company, "cost_center")
        if account:
            pe.append("deductions", {"account": account, "cost_center": cost_center, "amount": charges})
    if doc.trade_file and pe.meta.has_field("trade_file"):
        pe.trade_file = doc.trade_file
    pe.flags.ignore_permissions = True
    pe.insert()
    pe.submit()
    doc.db_set("payment_entry", pe.name)


def quick_cancel(doc):
    if doc.payment_entry and frappe.db.get_value("Payment Entry", doc.payment_entry, "docstatus") == 1:
        frappe.get_doc("Payment Entry", doc.payment_entry).cancel()


# ------------------------------------------------ tracking sync from payments
def _received_for_order(sales_order):
    """Everything received against the order and its invoices (in order currency)."""
    invoices = frappe.get_all("Sales Invoice Item", filters={"sales_order": sales_order, "docstatus": 1},
                              pluck="parent")
    names = [sales_order] + list(set(invoices))
    rows = frappe.get_all("Payment Entry Reference",
                          filters={"reference_name": ["in", names], "docstatus": 1},
                          fields=["allocated_amount", "parent"])
    total = sum(flt(r.allocated_amount) for r in rows)
    last = max((frappe.db.get_value("Payment Entry", r.parent, "posting_date") for r in rows), default=None)
    return total, last


def sync_order_tracking(sales_order):
    total, last = _received_for_order(sales_order)
    adv = frappe.db.get_value("Advance Payment", {"sales_order": sales_order, "status": ["!=", "Cancelled"]}, "name")
    if adv:
        doc = frappe.get_doc("Advance Payment", adv)
        doc.advance_received = min(total, flt(doc.advance_amount)) if flt(doc.advance_amount) else total
        doc.balance_received = max(total - flt(doc.advance_amount), 0)
        if doc.advance_received and not doc.advance_received_on:
            doc.advance_received_on = last
        if doc.balance_received and not doc.balance_received_on:
            doc.balance_received_on = last
        doc.save(ignore_permissions=True)
    cad = frappe.db.get_value("CAD Collection", {"sales_order": sales_order, "status": ["!=", "Cancelled"]}, "name")
    if cad:
        doc = frappe.get_doc("CAD Collection", cad)
        doc.amount_received = total
        if total and flt(total) + 0.01 >= flt(doc.amount):
            doc.paid_on = doc.paid_on or last
            doc.status = "Paid"
        doc.save(ignore_permissions=True)
    lc = frappe.db.get_value("Sales Order", sales_order, "custom_letter_of_credit") \
        if frappe.get_meta("Sales Order").has_field("custom_letter_of_credit") else None
    if lc and total:
        lc_amount = flt(frappe.db.get_value("Letter of Credit", lc, "lc_amount"))
        if lc_amount and total + 0.01 >= lc_amount * 0.95:
            frappe.db.set_value("Letter of Credit", lc, "status", "Paid")


def payment_entry_changed(doc, method=None):
    """on_submit / on_cancel of any Payment Entry."""
    try:
        orders = set()
        for ref in doc.references or []:
            if ref.reference_doctype == "Sales Order":
                orders.add(ref.reference_name)
            elif ref.reference_doctype == "Sales Invoice":
                orders.update(frappe.get_all("Sales Invoice Item",
                                             filters={"parent": ref.reference_name, "sales_order": ["is", "set"]},
                                             pluck="sales_order"))
                indent = frappe.db.get_value("Sales Invoice", ref.reference_name, "custom_indent_order") \
                    if frappe.get_meta("Sales Invoice").has_field("custom_indent_order") else None
                if indent:
                    frappe.get_doc("Indent Order", indent).save(ignore_permissions=True)
        for so in orders:
            sync_order_tracking(so)
    except Exception:
        frappe.log_error(title=f"IPSOL payment tracking sync for {doc.name} failed")
