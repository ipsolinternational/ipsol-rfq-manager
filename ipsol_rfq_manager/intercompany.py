"""Reviewed intercompany trade using ERPNext's native counterparty mapper.

Transaction currencies remain identical across native intercompany orders.
The buying reporting currency/FX snapshot is solely for management comparison.
No action submits orders, posts ledgers, or sends email.
"""
import frappe
from frappe.utils import getdate, today

from ipsol_rfq_manager.operations_common import check_company, company_query, readable
from ipsol_rfq_manager.operations_domain import intercompany_profit, number


def permission_query_conditions(user=None):
    if not {"System Manager", "IPSOL Costing Manager"}.intersection(frappe.get_roles(user)):
        return "1=0"
    quotes = frappe.get_list("Quotation", pluck="name", limit_page_length=0, user=user) if frappe.has_permission("Quotation", "read", user=user) else []
    if not quotes:
        return "1=0"
    names = ",".join(frappe.db.escape(n) for n in quotes)
    return "(%s) and (%s) and source_quotation in (%s) and (coalesce(customer_quotation,'')='' or customer_quotation in (%s))" % (
        company_query("selling_company", user), company_query("buying_company", user), names, names)


def has_permission(doc, user=None, ptype=None):
    if not {"System Manager", "IPSOL Costing Manager"}.intersection(frappe.get_roles(user)):
        return False
    if not doc.get("selling_company") or not doc.get("buying_company"):
        return ptype == "create"
    if any(not frappe.has_permission("Company", "read", doc=doc.get(f), user=user)
           for f in ("selling_company", "buying_company")):
        return False
    if doc.get("source_quotation") and not frappe.has_permission("Quotation", "read", doc=doc.source_quotation, user=user):
        return False
    if doc.get("customer_quotation") and not frappe.has_permission("Quotation", "read", doc=doc.customer_quotation, user=user):
        return False
    return True


def _validate_parties(doc):
    if doc.selling_company == doc.buying_company:
        frappe.throw("Choose two different legal companies.")
    check_company(doc.selling_company)
    check_company(doc.buying_company)
    customer = readable("Customer", doc.internal_customer)
    supplier = readable("Supplier", doc.internal_supplier)
    if customer.get("disabled") or not customer.get("is_internal_customer") or customer.get("represents_company") != doc.buying_company:
        frappe.throw("The internal customer must represent the buying company and be enabled.")
    if supplier.get("disabled") or not supplier.get("is_internal_supplier") or supplier.get("represents_company") != doc.selling_company:
        frappe.throw("The internal supplier must represent the selling company and be enabled.")
    allowed_customer_companies = {r.company for r in customer.get("companies", [])}
    allowed_supplier_companies = {r.company for r in supplier.get("companies", [])}
    if allowed_customer_companies and doc.selling_company not in allowed_customer_companies:
        frappe.throw("The internal customer does not allow the selling company.")
    if allowed_supplier_companies and doc.buying_company not in allowed_supplier_companies:
        frappe.throw("The internal supplier does not allow the buying company.")


def validate(doc, method=None):
    _validate_parties(doc)
    source = readable("Quotation", doc.source_quotation)
    if source.docstatus == 2 or source.company != doc.selling_company or source.quotation_to != "Customer" or source.party_name != doc.internal_customer:
        frappe.throw("Choose the selling company's active quotation to its internal customer.")
    doc.opportunity = source.get("opportunity")
    doc.selling_currency = source.currency
    try:
        fx = number(doc.transfer_exchange_rate, "Reporting exchange rate", positive=True)
    except ValueError as exc:
        frappe.throw(str(exc))
    if doc.buying_currency == source.currency and fx != 1:
        frappe.throw("The reporting exchange rate must be 1 when the currencies match.")
    if not doc.exchange_rate_date:
        frappe.throw("Record the reporting exchange-rate date.")
    if doc.costs_confirmed and not (doc.notes or "").strip():
        frappe.throw("Document the cost basis before confirming the cost inputs.")
    if doc.status not in ("Draft", "Orders Prepared", "In Progress", "Completed", "Cancelled"):
        frappe.throw("Invalid intercompany status.")
    before = doc.get_doc_before_save()
    if before and (before.sales_order or before.purchase_order):
        for key in ("selling_company", "buying_company", "internal_customer", "internal_supplier", "source_quotation"):
            if before.get(key) != doc.get(key):
                frappe.throw("Company, party and source links are fixed after preparing an order.")
    for key, dt, company, party_field, party in (
        ("sales_order", "Sales Order", doc.selling_company, "customer", doc.internal_customer),
        ("purchase_order", "Purchase Order", doc.buying_company, "supplier", doc.internal_supplier),
    ):
        if not doc.get(key):
            continue
        order = readable(dt, doc.get(key))
        if order.company != company or order.get(party_field) != party or order.get("ipsol_intercompany_deal") != doc.name:
            frappe.throw("The linked order is not part of this intercompany deal.")
        if doc.status == "Cancelled" and order.docstatus != 2:
            frappe.throw("Cancel the linked native orders through their own approval workflow first.")
    customer_total = None
    if doc.customer_quotation:
        qt = readable("Quotation", doc.customer_quotation)
        if qt.company != doc.buying_company or qt.docstatus == 2:
            frappe.throw("Choose an active end-customer quotation of the buying company.")
        if qt.currency == doc.buying_currency:
            customer_total = qt.net_total
        else:
            # Snapshot rate belongs to transfer currency only; a third currency
            # must be converted explicitly rather than silently mixed.
            frappe.throw("The end-customer quotation must use the selected buying reporting currency.")
    try:
        values = intercompany_profit(source.net_total, doc.selling_purchase_cost,
            doc.selling_expenses, fx, doc.buying_landed_expenses, customer_total)
    except ValueError as exc:
        frappe.throw(str(exc))
    for key, value in values.items():
        doc.set(key, value)
    if not doc.costs_confirmed:
        doc.selling_estimated_profit = None
        doc.buying_estimated_profit = None


def validate_order(doc, method=None):
    before = doc.get_doc_before_save()
    if before and before.get("ipsol_intercompany_deal") and before.ipsol_intercompany_deal != doc.get("ipsol_intercompany_deal"):
        frappe.throw("The intercompany deal reference cannot be removed or changed on an existing order.")
    if not doc.get("ipsol_intercompany_deal") or doc.docstatus == 2:
        return
    deal = readable("IPSOL Intercompany Deal", doc.ipsol_intercompany_deal)
    _validate_parties(deal)
    source = readable("Quotation", deal.source_quotation)
    is_sales = doc.doctype == "Sales Order"
    expected_company = deal.selling_company if is_sales else deal.buying_company
    party = doc.customer if is_sales else doc.supplier
    expected_party = deal.internal_customer if is_sales else deal.internal_supplier
    if doc.company != expected_company or party != expected_party or doc.currency != source.currency:
        frappe.throw("Intercompany orders must retain the deal's company, internal party and transaction currency.")
    if deal.status == "Cancelled":
        frappe.throw("This intercompany deal is cancelled.")
    if is_sales:
        if any(r.get("prevdoc_docname") != source.name for r in doc.items):
            frappe.throw("Every intercompany Sales Order item must come from the linked internal quotation.")
    else:
        if not deal.sales_order or doc.get("inter_company_order_reference") != deal.sales_order:
            frappe.throw("Create this purchase order from the deal's submitted intercompany Sales Order.")
        so = readable("Sales Order", deal.sales_order)
        if so.docstatus != 1:
            frappe.throw("The selling company's Sales Order must be submitted first.")
        ids = {r.name for r in so.items}
        if any(r.get("sales_order_item") not in ids for r in doc.items):
            frappe.throw("Every purchase row must link a row of the intercompany Sales Order.")


def _locked_deal(name):
    doc = readable("IPSOL Intercompany Deal", name, "write")
    frappe.db.get_value(doc.doctype, name, "name", for_update=True)
    doc.reload()
    validate(doc)
    if doc.status in ("Cancelled", "Completed"):
        frappe.throw("This deal no longer accepts new draft orders.")
    return doc


@frappe.whitelist()
def prepare_sales_order(deal, delivery_date):
    doc = _locked_deal(deal)
    if doc.sales_order:
        return readable("Sales Order", doc.sales_order).as_dict()
    source = readable("Quotation", doc.source_quotation)
    if source.docstatus != 1:
        frappe.throw("Review and submit the internal customer quotation first.")
    if not delivery_date or getdate(delivery_date) < getdate(today()):
        frappe.throw("Choose a current or future delivery date.")
    frappe.db.get_value("Quotation", source.name, "name", for_update=True)
    existing = frappe.get_all("Sales Order Item", filters={"prevdoc_docname": source.name,
                               "docstatus": ["<", 2]}, pluck="parent", limit_page_length=1)
    if existing:
        frappe.throw("An active Sales Order already uses this internal quotation. Review it before creating another.")
    from erpnext.selling.doctype.quotation.quotation import make_sales_order
    order = make_sales_order(source.name)
    order.ipsol_intercompany_deal = doc.name
    order.delivery_date = delivery_date
    for row in order.items:
        row.delivery_date = delivery_date
    order.insert()
    doc.sales_order = order.name
    doc.status = "Orders Prepared"
    doc.save()
    return order.as_dict()


@frappe.whitelist()
def prepare_purchase_order(deal, schedule_date):
    doc = _locked_deal(deal)
    if doc.purchase_order:
        return readable("Purchase Order", doc.purchase_order).as_dict()
    if not doc.sales_order:
        frappe.throw("Prepare the selling company's Sales Order first.")
    source = readable("Sales Order", doc.sales_order)
    if source.docstatus != 1:
        frappe.throw("Review and submit the selling company's Sales Order first.")
    if not schedule_date or getdate(schedule_date) < getdate(today()):
        frappe.throw("Choose a current or future required-by date.")
    frappe.db.get_value("Sales Order", source.name, "name", for_update=True)
    existing = frappe.get_all("Purchase Order", filters={"inter_company_order_reference": source.name,
                             "docstatus": ["<", 2]}, pluck="name", limit_page_length=1)
    if existing:
        frappe.throw("An active counterpart Purchase Order already exists. Review it before creating another.")
    from erpnext.selling.doctype.sales_order.sales_order import make_inter_company_purchase_order
    order = make_inter_company_purchase_order(source.name)
    # Native mapper may select the first of several internal Suppliers. Fail
    # closed instead of changing the party after taxes/addresses were resolved.
    if order.company != doc.buying_company or order.supplier != doc.internal_supplier:
        frappe.throw("ERPNext resolved a different internal supplier/company. Correct the internal party and address configuration first.")
    for private_source in ("ipsol_costing", "ipsol_opportunity"):
        if order.meta.has_field(private_source):
            order.set(private_source, None)
    order.ipsol_intercompany_deal = doc.name
    order.schedule_date = schedule_date
    for row in order.items:
        row.schedule_date = schedule_date
    order.insert()
    doc.purchase_order = order.name
    doc.status = "In Progress"
    doc.save()
    return order.as_dict()


@frappe.whitelist()
def report(company=None):
    if company:
        check_company(company)
    rows = frappe.get_list("IPSOL Intercompany Deal",
        or_filters={"selling_company": company, "buying_company": company} if company else None,
        fields=["name", "selling_company", "buying_company", "source_quotation", "sales_order", "purchase_order",
                "status", "selling_currency", "buying_currency", "transfer_total", "buying_transfer_total",
                "selling_estimated_profit", "buying_estimated_profit", "costs_confirmed", "exchange_rate_date"],
        order_by="modified desc", limit_page_length=500)
    rows = [row for row in rows if has_permission(frappe.get_doc("IPSOL Intercompany Deal", row.name)) is not False]
    for row in rows:
        if not row.costs_confirmed:
            row.selling_estimated_profit = row.buying_estimated_profit = None
    return {"rows": rows, "truncated": len(rows) == 500,
            "note": "Each company's profit stays in its stated currency. Profit is shown only after Cost Inputs Reviewed is checked; estimates use the recorded cost inputs and dated reporting FX. Do not sum currencies."}


@frappe.whitelist()
def export_report(company=None, format="xlsx"):
    from ipsol_rfq_manager.reporting import download
    data = report(company)
    if data["truncated"]:
        frappe.throw("Narrow the company filter before exporting more than 500 deals.")
    columns = [("name", "Deal"), ("selling_company", "Selling Company"), ("buying_company", "Buying Company"),
               ("source_quotation", "Internal Quotation"), ("sales_order", "Selling Order"),
               ("purchase_order", "Buying Order"), ("status", "Status"), ("selling_currency", "Selling Currency"),
               ("transfer_total", "Transfer Total"), ("selling_estimated_profit", "Seller Estimated Profit"),
               ("buying_currency", "Buying Reporting Currency"), ("buying_transfer_total", "Transfer in Reporting Currency"),
               ("buying_estimated_profit", "Buyer Estimated Profit")]
    return download("Intercompany Trading", columns, data["rows"], format, note=data["note"])
