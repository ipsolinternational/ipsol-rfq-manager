"""Link a submitted Sales Invoice that was made on its own to its Sales Order (and Delivery Note).

An invoice that is already submitted - and often already reported to FBR - must not be cancelled
and made again just to get the links. This fills the links in place, the same ones ERPNext writes
when the invoice is made from the order, and then lets ERPNext recount billed amounts on the order
and the delivery note:

- each invoice line gets sales_order / so_detail, and delivery_note / dn_detail when delivered;
- a line whose item is a duplicate of the order line (same item name) takes the order's item code;
- when the invoice has no payment terms, it takes the order's terms and due date (30 days net etc.),
  in the invoice, its payment schedule and the payment ledger, so ageing and overdue are right.

Amounts, taxes and GL entries are not touched.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate


def _norm(text):
    return " ".join((text or "").lower().split())


def match_lines(si_items, so_items):
    """Pure matching: invoice lines -> order lines. Same item code first, then same item name;
    quantity must fit what the order line still has unbilled. Returns {si_row: so_row}."""
    left = {r["name"]: flt(r["qty"]) - flt(r.get("billed_qty")) for r in so_items}
    out = {}
    for rule in ("code", "name"):
        for si in si_items:
            if si["name"] in out:
                continue
            for so in so_items:
                same = (si["item_code"] == so["item_code"]) if rule == "code" else \
                    (_norm(si.get("item_name")) and _norm(si.get("item_name")) == _norm(so.get("item_name")))
                if same and left[so["name"]] + 1e-9 >= flt(si["qty"]):
                    out[si["name"]] = so["name"]
                    left[so["name"]] -= flt(si["qty"])
                    break
    return out


@frappe.whitelist()
def order_candidates(sales_invoice):
    si = frappe.get_doc("Sales Invoice", sales_invoice)
    return frappe.get_all("Sales Order", filters={"customer": si.customer, "company": si.company,
                                                   "docstatus": 1, "per_billed": ["<", 100]},
                          fields=["name", "transaction_date", "grand_total", "currency", "per_billed",
                                  "per_delivered"], order_by="transaction_date desc", limit=50)


@frappe.whitelist()
def invoice_candidates(sales_order):
    """Submitted invoices of the same customer and company with lines not linked to any order."""
    so = frappe.get_doc("Sales Order", sales_order)
    names = frappe.get_all("Sales Invoice Item", filters={"docstatus": 1, "sales_order": ["in", ["", None]]},
                           pluck="parent", distinct=True, limit=5000)
    if not names:
        return []
    return frappe.get_all("Sales Invoice", filters={"name": ["in", names], "customer": so.customer,
                                                     "company": so.company, "is_return": 0, "docstatus": 1},
                          fields=["name", "posting_date", "grand_total", "currency", "outstanding_amount"],
                          order_by="posting_date desc", limit=50)


@frappe.whitelist()
def link_invoice_to_order(sales_invoice, sales_order):
    si = frappe.get_doc("Sales Invoice", sales_invoice)
    so = frappe.get_doc("Sales Order", sales_order)
    if not (frappe.has_permission("Sales Invoice", "write", si) and
            frappe.has_permission("Sales Order", "read", so)):
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    if si.docstatus != 1 or so.docstatus != 1:
        frappe.throw(_("Both the invoice and the order must be submitted."))
    if si.is_return:
        frappe.throw(_("Credit notes are linked through their original invoice."))
    if si.customer != so.customer or si.company != so.company:
        frappe.throw(_("The invoice and the order are for a different customer or company."))
    if si.currency != so.currency:
        frappe.throw(_("The invoice and the order are in different currencies."))

    # billed qty already on each order line from other invoices
    billed = {}
    for r in frappe.get_all("Sales Invoice Item", filters={"so_detail": ["in", [i.name for i in so.items]],
                                                          "docstatus": 1, "parent": ["!=", si.name]},
                            fields=["so_detail", "qty"]):
        billed[r.so_detail] = billed.get(r.so_detail, 0) + flt(r.qty)
    so_rows = [{"name": i.name, "item_code": i.item_code, "item_name": i.item_name, "qty": i.qty,
                "billed_qty": billed.get(i.name, 0)} for i in so.items]
    si_rows = [{"name": i.name, "item_code": i.item_code, "item_name": i.item_name, "qty": i.qty}
               for i in si.items if not i.so_detail]
    if not si_rows:
        frappe.throw(_("Every line of this invoice is already linked to an order."))
    matches = match_lines(si_rows, so_rows)
    missing = [r["item_name"] or r["item_code"] for r in si_rows if r["name"] not in matches]
    if missing:
        frappe.throw(_("These invoice lines do not match a line of {0} (item or quantity): {1}")
                     .format(so.name, ", ".join(missing)))

    so_items = {i.name: i for i in so.items}
    notes, dns = [], set()
    for row in si.items:
        so_detail = matches.get(row.name)
        if not so_detail:
            continue
        so_item = so_items[so_detail]
        values = {"sales_order": so.name, "so_detail": so_detail}
        if row.item_code != so_item.item_code:
            notes.append(_("line {0}: item {1} replaced by the order's item {2}")
                         .format(row.idx, row.item_code, so_item.item_code))
            values["item_code"] = so_item.item_code
        dn_row = frappe.get_all("Delivery Note Item", filters={"so_detail": so_detail, "docstatus": 1},
                                fields=["name", "parent"], order_by="creation", limit=1)
        if dn_row and not row.dn_detail:
            values.update(delivery_note=dn_row[0].parent, dn_detail=dn_row[0].name)
            dns.add(dn_row[0].parent)
        frappe.db.set_value("Sales Invoice Item", row.name, values, update_modified=False)

    # payment terms / due date from the order when the invoice had none
    if not si.payment_terms_template and so.payment_terms_template:
        due = _due_date(so.payment_terms_template, si.posting_date) or si.due_date
        if getdate(due) != getdate(si.due_date):
            notes.append(_("due date {0} -> {1} ({2})").format(si.due_date, due, so.payment_terms_template))
        si.db_set({"payment_terms_template": so.payment_terms_template, "due_date": due},
                  update_modified=False)
        if len(si.payment_schedule) == 1:
            frappe.db.set_value("Payment Schedule", si.payment_schedule[0].name, "due_date", due,
                                update_modified=False)
        if frappe.db.has_column("Payment Ledger Entry", "due_date"):
            frappe.db.sql("""update `tabPayment Ledger Entry` set due_date=%s
                             where voucher_type='Sales Invoice' and voucher_no=%s and delinked=0""",
                          (due, si.name))

    # let ERPNext recount billed amounts / % billed / status on the order and delivery notes
    si = frappe.get_doc("Sales Invoice", si.name)
    si.update_prevdoc_status()
    if hasattr(si, "update_billing_status_in_dn"):
        si.update_billing_status_in_dn(update_modified=False)
    so = frappe.get_doc("Sales Order", so.name)
    so.set_status(update=True)
    for dn in dns:
        d = frappe.get_doc("Delivery Note", dn)
        d.update_billing_percentage(update_modified=False)
        d.set_status(update=True)
    si.set_status(update=True)

    msg = _("Invoice {0} is now linked to order {1}").format(si.name, so.name)
    if dns:
        msg += _(" and delivery note {0}").format(", ".join(sorted(dns)))
    if notes:
        msg += " (" + "; ".join(notes) + ")"
    si.add_comment("Info", msg)
    so.add_comment("Info", msg)
    return {"message": msg, "per_billed": frappe.db.get_value("Sales Order", so.name, "per_billed"),
            "due_date": str(frappe.db.get_value("Sales Invoice", si.name, "due_date"))}


def _due_date(template, posting_date):
    try:
        from erpnext.accounts.party import get_due_date_from_template
        return get_due_date_from_template(template, posting_date, None)
    except Exception:
        return None
