"""Opportunity tab "Orders & Payments": customer side (quotations, customer PO /
Sales Order, invoices, LC / CAD / advance) and supplier side (Purchase Orders,
supplier invoices) of one case, with one payment-terms timeline for both sides.

Read-only summary: every action opens or creates the real ERPNext document."""

import frappe
from frappe.utils import flt, getdate, nowdate, strip_html

from ipsol_comms.services.common import safe_scope
from ipsol_comms.services.costing_calc import due_state


def _fields(doctype, wanted):
    meta = frappe.get_meta(doctype)
    std = {"name", "docstatus", "creation", "modified", "owner"}
    return [f for f in wanted if f in std or meta.has_field(f)]


def _list(doctype, filters, wanted, order_by="creation desc"):
    if not frappe.has_permission(doctype, "read"):
        return []
    return frappe.get_list(doctype, filters=filters, fields=_fields(doctype, wanted),
                           order_by=order_by, limit_page_length=200)


def _parents(child, filters):
    return sorted(set(frappe.get_all(child, filters=filters, pluck="parent", limit_page_length=0)))


def case_scope(doc):
    """This inquiry plus its linked IPSOL / NIKEON inquiry, and their case numbers."""
    opps = [doc.name]
    linked = doc.get("custom_linked_inquiry")
    if linked and frappe.db.exists("Opportunity", linked):
        opps.append(linked)
    cases = [c for c in (frappe.db.get_value("Opportunity", o, "custom_case_no") for o in opps) if c]
    return opps, cases


def own_company_only(rows, company):
    """A case is shown from its own company's side only. For an IPSOL case sourced through NIKEON,
    NIKEON is simply the supplier: NIKEON's own sales order, purchase orders, invoices and accounts
    stay in the NIKEON case (and the other way round). Pure."""
    if not company:
        return list(rows)
    return [r for r in rows if (r.get("company") or company) == company]


def build(doc, all_companies=False):
    """Orders of the case. By default only the case's own company documents (see own_company_only);
    the linked IPSOL / NIKEON inquiry is still used to find them. all_companies=True keeps both sides
    (logistics: the supplier's shipment is tracked on the buyer's case too)."""
    opps, cases = case_scope(doc)
    today = getdate(nowdate())
    own = None if all_companies else doc.get("company")

    quotations = _list("Quotation", {"opportunity": ["in", opps], "docstatus": ["<", 2]},
        ["name", "company", "customer_name", "transaction_date", "valid_till", "grand_total", "currency",
         "status", "docstatus", "custom_costing_sheet", "custom_payment_terms_text"])
    quotations = own_company_only(quotations, own)
    qnames = [q.name for q in quotations]

    so_names = set(_parents("Sales Order Item", {"prevdoc_docname": ["in", qnames], "docstatus": ["<", 2]})) \
        if qnames else set()
    if cases and frappe.get_meta("Sales Order").has_field("trade_file"):
        so_names |= set(frappe.get_all("Sales Order", filters={"trade_file": ["in", cases], "docstatus": ["<", 2]},
                                       pluck="name"))
    sales_orders = _list("Sales Order", {"name": ["in", sorted(so_names)]},
        ["name", "company", "customer", "customer_name", "po_no", "po_date", "custom_pi_no", "transaction_date",
         "delivery_date", "grand_total", "currency", "conversion_rate", "status", "docstatus", "per_delivered", "per_billed",
         "advance_paid", "custom_payment_method", "custom_payment_terms_text", "custom_letter_of_credit",
         "custom_cad_collection", "custom_advance_payment", "custom_costing_sheet", "custom_customer_po_file",
         "custom_shipment_mode"]) \
        if so_names else []
    sales_orders = own_company_only(sales_orders, own)
    sos = [s.name for s in sales_orders]

    sq_names = []
    if opps:
        from ipsol_comms.services.costing import supplier_quotations
        for o in opps:
            sq_names += [sq.name for sq in supplier_quotations(o)]
    po_names = set()
    if sos:
        po_names |= set(_parents("Purchase Order Item", {"sales_order": ["in", sos], "docstatus": ["<", 2]}))
    if sq_names:
        po_names |= set(_parents("Purchase Order Item", {"supplier_quotation": ["in", sq_names], "docstatus": ["<", 2]}))
    if cases and frappe.get_meta("Purchase Order").has_field("trade_file"):
        po_names |= set(frappe.get_all("Purchase Order", filters={"trade_file": ["in", cases], "docstatus": ["<", 2]},
                                       pluck="name"))
    purchase_orders = _list("Purchase Order", {"name": ["in", sorted(po_names)]},
        ["name", "company", "supplier", "supplier_name", "transaction_date", "schedule_date", "grand_total",
         "currency", "status", "docstatus", "per_received", "per_billed", "advance_paid", "incoterm", "custom_payment_method",
         "payment_terms_template"]) if po_names else []
    purchase_orders = own_company_only(purchase_orders, own)
    pos = [p.name for p in purchase_orders]
    # the supplier's own payment terms come from its offer
    for po in purchase_orders:
        sq = frappe.get_all("Purchase Order Item", filters={"parent": po.name, "supplier_quotation": ["is", "set"]},
                            pluck="supplier_quotation", limit=1)
        po.supplier_quotation = sq[0] if sq else None
        po.offer_terms = strip_html(frappe.db.get_value("Supplier Quotation", sq[0], "terms") or "")[:400] if sq else ""

    inv_fields = ["name", "company", "posting_date", "due_date", "grand_total", "outstanding_amount", "currency",
                  "status", "docstatus", "is_return"]
    si_names = _parents("Sales Invoice Item", {"sales_order": ["in", sos]}) if sos else []
    pi_names = _parents("Purchase Invoice Item", {"purchase_order": ["in", pos]}) if pos else []
    sales_invoices = _list("Sales Invoice", {"name": ["in", si_names], "docstatus": ["<", 2]},
                           inv_fields + ["customer_name"]) if si_names else []
    purchase_invoices = _list("Purchase Invoice", {"name": ["in", pi_names], "docstatus": ["<", 2]},
                              inv_fields + ["supplier_name", "bill_no"]) if pi_names else []

    pay_docs = []
    if sos:
        for dt, wanted in (("Letter of Credit", ["name", "lc_no", "status", "lc_amount", "currency", "expiry_date",
                                                 "latest_shipment_date", "sales_order"]),
                           ("CAD Collection", ["name", "status", "amount", "currency", "maturity_date",
                                               "amount_received", "sales_order"]),
                           ("Advance Payment", ["name", "status", "advance_amount", "advance_due_date",
                                                "advance_received", "balance_amount", "balance_due_date",
                                                "balance_received", "outstanding", "currency", "sales_order"])):
            if frappe.db.table_exists(dt):
                for row in _list(dt, {"sales_order": ["in", sos]}, wanted):
                    row.doctype = dt
                    pay_docs.append(row)

    # one timeline of what is due, both sides
    schedule = []
    parents = [("Sales Order", s, "customer") for s in sales_orders if s.docstatus == 1] + \
              [("Purchase Order", p, "supplier") for p in purchase_orders if p.docstatus == 1]
    invoiced_so = {r.sales_order for r in frappe.get_all("Sales Invoice Item",
                   filters={"sales_order": ["in", sos], "docstatus": 1}, fields=["sales_order"])} if sos else set()
    invoiced_po = {r.purchase_order for r in frappe.get_all("Purchase Invoice Item",
                   filters={"purchase_order": ["in", pos], "docstatus": 1}, fields=["purchase_order"])} if pos else set()
    for dt, d, side in parents:
        if (side == "customer" and d.name in invoiced_so) or (side == "supplier" and d.name in invoiced_po):
            continue  # the invoice's own due dates replace the order's
        for r in frappe.get_all("Payment Schedule", filters={"parenttype": dt, "parent": d.name},
                                fields=["due_date", "payment_amount", "paid_amount", "outstanding", "description",
                                        "payment_term", "invoice_portion"], order_by="idx asc"):
            schedule.append({"side": side, "doctype": dt, "name": d.name, "party": d.get("customer_name") or d.get("supplier_name") or d.get("supplier"),
                             "due_date": str(r.due_date) if r.due_date else None, "amount": flt(r.payment_amount),
                             "paid": flt(r.paid_amount), "outstanding": flt(r.outstanding if r.outstanding is not None else r.payment_amount),
                             "currency": d.currency, "label": r.description or r.payment_term or f"{flt(r.invoice_portion)}%"})
    for dt, rows, side in (("Sales Invoice", sales_invoices, "customer"), ("Purchase Invoice", purchase_invoices, "supplier")):
        for inv in rows:
            if inv.docstatus != 1 or inv.get("is_return"):
                continue
            schedule.append({"side": side, "doctype": dt, "name": inv.name,
                             "party": inv.get("customer_name") or inv.get("supplier_name"),
                             "due_date": str(inv.due_date) if inv.due_date else None, "amount": flt(inv.grand_total),
                             "paid": flt(inv.grand_total) - flt(inv.outstanding_amount),
                             "outstanding": flt(inv.outstanding_amount), "currency": inv.currency, "label": "Invoice"})
    for row in schedule:
        row["state"] = due_state(row["due_date"], row["outstanding"], today)
    schedule.sort(key=lambda r: (r["due_date"] or "9999-12-31", r["side"]))

    def total(rows, field, side=None):
        out = {}
        for r in rows:
            if side and r.get("side") != side:
                continue
            out[r["currency"]] = out.get(r["currency"], 0) + flt(r[field])
        return {k: round(v, 2) for k, v in out.items()}

    dn_names = sorted(set(_parents("Delivery Note Item", {"against_sales_order": ["in", sos], "docstatus": ["<", 2]}))) \
        if sos else []
    delivery_notes = _list("Delivery Note", {"name": ["in", dn_names]},
        ["name", "company", "customer_name", "posting_date", "docstatus", "status", "grand_total", "currency",
         "custom_delivery_by", "custom_courier_company", "custom_tracking_no", "transporter_name", "vehicle_no",
         "lr_no", "custom_received_on", "custom_received_by", "custom_received_copy", "per_billed"]) if dn_names else []
    delivery_notes = own_company_only(delivery_notes, own)
    indents = _list("Indent Order", {"opportunity": ["in", opps], "docstatus": ["<", 2]},
        ["name", "company", "principal", "customer_name", "status", "currency", "order_value", "commission_percent",
         "commission_amount", "invoice_total", "est_sales_tax", "est_income_tax", "net_commission", "tax_template",
         "income_tax_basis", "sales_invoice", "payment_entry", "shipped_on", "expected_payment_date",
         "customer_paid_on", "customer_po_no", "customer_payment_method", "commission_payment_method"]) if frappe.db.exists("DocType", "Indent Order") else []
    indents = own_company_only(indents, own)
    for ind in indents:
        if ind.get("sales_invoice"):
            ind["invoice_outstanding"] = flt(frappe.db.get_value("Sales Invoice", ind.sales_invoice, "outstanding_amount"))
    if own:  # the case numbers (accounts, expenses) of this company only
        cases = [c for c in cases if frappe.db.get_value("Trade File", c, "company") in (own, None)]
    return {"opportunities": opps if not own else [doc.name], "linked_opportunities": opps, "cases": cases, "case_type": doc.get("custom_case_type") or "Trading",
            "indent_orders": indents, "delivery_notes": delivery_notes, "quotations": quotations, "sales_orders": sales_orders,
            "purchase_orders": purchase_orders, "sales_invoices": sales_invoices,
            "purchase_invoices": purchase_invoices, "payment_docs": pay_docs, "schedule": schedule,
            "totals": {"receivable": total(schedule, "outstanding", "customer"),
                       "payable": total(schedule, "outstanding", "supplier"),
                       "received": total(schedule, "paid", "customer"),
                       "paid": total(schedule, "paid", "supplier")}}


@frappe.whitelist()
def case_orders(opportunity):
    return build(safe_scope("Opportunity", opportunity))
