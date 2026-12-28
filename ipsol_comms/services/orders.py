"""Phase 3: Sales Order (customer PO, Proforma Invoice number, bank), Purchase
Orders straight from the costing, NIKEON <-> IPSOL inter-company orders and
Letter of Credit deadline reminders."""

import frappe
from frappe.utils import add_days, cint, flt, getdate, nowdate

from ipsol_comms.services.costing_calc import next_revision

LC_REMINDER_DAYS = (14, 5)


def _opportunity(doc):
    from ipsol_comms.services.cases import opportunity_for
    try:
        return opportunity_for(doc)
    except Exception:
        return None


def _case_no(doc):
    if doc.get("trade_file"):
        return doc.trade_file
    opp = _opportunity(doc)
    return frappe.db.get_value("Opportunity", opp, "custom_case_no") if opp else None


# ------------------------------------------------------------- Sales Order
def default_bank_account(company, currency):
    """The company's bank account in the order currency (for the Proforma)."""
    rows = frappe.get_all("Bank Account", filters={"company": company, "is_company_account": 1, "disabled": 0},
                          fields=["name", "account"])
    for row in rows:
        if row.account and frappe.db.get_value("Account", row.account, "account_currency") == currency:
            return row.name
    return rows[0].name if len(rows) == 1 else None


def so_before_validate(doc, method=None):
    from ipsol_comms.services.quotation import sync_freight_row
    if doc.docstatus == 0:
        if not doc.get("custom_our_bank_account") and doc.company and doc.currency:
            doc.custom_our_bank_account = default_bank_account(doc.company, doc.currency)
        if doc.meta.has_field("custom_source_supplier_quotation") and not doc.get("custom_source_supplier_quotation"):
            qtn = next((i.prevdoc_docname for i in doc.items if i.get("prevdoc_docname")), None)
            if qtn:
                src = frappe.db.get_value("Quotation", qtn, ["custom_source_supplier_quotation",
                                                             "custom_source_supplier"], as_dict=True) or {}
                doc.custom_source_supplier_quotation = src.get("custom_source_supplier_quotation")
                doc.custom_source_supplier = src.get("custom_source_supplier")
        sync_freight_row(doc)


def so_validate(doc, method=None):
    if doc.docstatus == 1 or doc.get("__islocal"):
        return
    if doc.get("custom_payment_method") in ("LC at Sight", "LC Usance", "Advance + LC") and doc.get("custom_letter_of_credit"):
        lc = frappe.db.get_value("Letter of Credit", doc.custom_letter_of_credit,
                                 ["latest_shipment_date", "expiry_date"], as_dict=True)
        if lc and doc.delivery_date and lc.latest_shipment_date and \
                getdate(doc.delivery_date) > getdate(lc.latest_shipment_date):
            frappe.msgprint(f"Delivery date is after the LC's latest shipment date ({lc.latest_shipment_date}).",
                            indicator="orange", alert=True)


def so_before_submit(doc, method=None):
    """A case order needs the customer's PO, and gets its Proforma Invoice number."""
    case_no = _case_no(doc)
    if case_no and not (doc.get("po_no") or "").strip():
        frappe.throw("Enter the Customer's PO No. before submitting the Sales Order.")
    if case_no and not doc.get("custom_pi_no"):
        frappe.db.sql("select name from `tabTrade File` where name=%s for update", case_no)
        base = f"PI-{case_no}"
        used = frappe.get_all("Sales Order", filters={"custom_pi_no": ["like", f"{base}-R%"]}, pluck="custom_pi_no")
        doc.custom_pi_no = f"{base}-R{next_revision(used, base):02d}"


# ----------------------------------------------- Purchase Orders from costing
def _costing_for(so):
    if so.get("custom_costing_sheet") and frappe.db.exists("Costing Sheet", so.custom_costing_sheet):
        return frappe.get_doc("Costing Sheet", so.custom_costing_sheet)
    quotations = {i.prevdoc_docname for i in so.items if i.get("prevdoc_docname")}
    for q in quotations:
        cs = frappe.db.get_value("Quotation", q, "custom_costing_sheet")
        if cs:
            return frappe.get_doc("Costing Sheet", cs)
    return None


@frappe.whitelist()
def make_purchase_orders(sales_order):
    """One draft PO per supplier chosen in the costing, at the supplier's price
    and currency, linked to the Sales Order lines."""
    from erpnext.setup.utils import get_exchange_rate

    so = frappe.get_doc("Sales Order", sales_order)
    if not frappe.has_permission("Purchase Order", "create"):
        frappe.throw("Not permitted", frappe.PermissionError)
    if so.docstatus != 1:
        frappe.throw("Submit the Sales Order first.")
    costing = _costing_for(so)
    if not costing:
        frappe.throw("No Costing Sheet is linked to this order's quotation; create the Purchase Order manually.")
    by_item = {}
    for line in costing.lines:
        if line.supplier:
            by_item.setdefault(line.item_code, line)
    already = set(frappe.get_all("Purchase Order Item", filters={"sales_order": so.name, "docstatus": ["<", 2]},
                                 pluck="sales_order_item"))
    groups = {}
    for item in so.items:
        line = by_item.get(item.item_code)
        if not line or item.name in already:
            continue
        key = (line.supplier, line.supplier_currency or so.currency)
        groups.setdefault(key, []).append((item, line))
    if not groups:
        frappe.throw("Purchase Orders already exist for every costed line, or the costing has no suppliers.")
    company_currency = frappe.get_cached_value("Company", so.company, "default_currency")
    created = []
    for (supplier, currency), rows in groups.items():
        po = frappe.new_doc("Purchase Order")
        po.update({"supplier": supplier, "company": so.company, "transaction_date": nowdate(),
                   "schedule_date": so.delivery_date or add_days(nowdate(), 30), "currency": currency,
                   "conversion_rate": 1.0 if currency == company_currency else
                   flt(get_exchange_rate(currency, company_currency, nowdate())) or 1.0,
                   "ignore_pricing_rule": 1, "incoterm": None})
        if po.meta.has_field("trade_file") and so.get("trade_file"):
            po.trade_file = so.trade_file
        for item, line in rows:
            po.append("items", {"item_code": item.item_code, "qty": item.qty, "uom": item.uom,
                                "description": item.description, "rate": flt(line.supplier_rate),
                                "schedule_date": item.delivery_date or po.schedule_date,
                                "warehouse": item.warehouse, "sales_order": so.name,
                                "sales_order_item": item.name,
                                "supplier_quotation": line.supplier_quotation or None})
        sq = next((line.supplier_quotation for _, line in rows if line.supplier_quotation), None)
        if sq:
            po.incoterm = frappe.db.get_value("Supplier Quotation", sq, "incoterm")
        po.insert()
        created.append(po.name)
    return created


INTER_COMPANY_PRICE_LIST = "Inter-Company USD"


def _seller_case(po, seller_company):
    """(case number, opportunity) of the selling company for an inter-company PO."""
    opp = frappe.db.get_value("Trade File", po.get("trade_file"), "opportunity") if po.get("trade_file") else None
    linked = frappe.db.get_value("Opportunity", opp, "custom_linked_inquiry") if opp else None
    for o in (linked, opp):
        if o and frappe.db.get_value("Opportunity", o, "company") == seller_company:
            return frappe.db.get_value("Opportunity", o, "custom_case_no"), o
    return None, None


def po_before_validate(doc, method=None):
    """ERPNext maps inter-company orders only on a price list that is both buying and selling."""
    if doc.docstatus or not doc.supplier:
        return
    if frappe.db.get_value("Supplier", doc.supplier, "is_internal_supplier") and \
            frappe.db.exists("Price List", INTER_COMPANY_PRICE_LIST):
        pl = doc.get("buying_price_list")
        if not pl or not frappe.db.get_value("Price List", pl, "selling"):
            doc.buying_price_list = INTER_COMPANY_PRICE_LIST
            doc.price_list_currency = frappe.db.get_value("Price List", INTER_COMPANY_PRICE_LIST, "currency")


# ------------------------------------------------- NIKEON <-> IPSOL orders
def po_on_submit(doc, method=None):
    """IPSOL buys from NIKEON: NIKEON's Sales Order is drafted automatically."""
    try:
        represents = frappe.db.get_value("Supplier", doc.supplier, ["is_internal_supplier", "represents_company"],
                                         as_dict=True) or {}
        if not represents.get("is_internal_supplier") or not represents.get("represents_company"):
            return
        if frappe.db.exists("Sales Order", {"inter_company_order_reference": doc.name, "docstatus": ["<", 2]}):
            return
        from erpnext.buying.doctype.purchase_order.purchase_order import make_inter_company_sales_order
        so = make_inter_company_sales_order(doc.name)
        so.delivery_date = so.delivery_date or doc.schedule_date
        so.po_no = so.get("po_no") or doc.name
        so.po_date = so.get("po_date") or doc.transaction_date
        # the seller's own case: NIKEON's linked inquiry, not IPSOL's case number
        seller_case, seller_opp = _seller_case(doc, so.company)
        if so.meta.has_field("trade_file"):
            so.trade_file = seller_case
        for item in so.items:
            item.delivery_date = item.delivery_date or doc.schedule_date
            if item.meta.has_field("trade_file"):
                item.trade_file = seller_case
        for row in so.get("taxes") or []:
            if row.meta.has_field("trade_file"):
                row.trade_file = seller_case
        if seller_opp:
            q = frappe.get_all("Quotation", filters={"opportunity": seller_opp, "docstatus": 1},
                               fields=["name", "custom_costing_sheet"], order_by="creation desc", limit=1)
            if q:
                for item in so.items:
                    item.prevdoc_docname = item.get("prevdoc_docname") or q[0].name
                if so.meta.has_field("custom_costing_sheet") and q[0].get("custom_costing_sheet"):
                    so.custom_costing_sheet = q[0].custom_costing_sheet
        so.flags.ignore_permissions = True
        so.insert()
        frappe.msgprint(f"NIKEON Sales Order {so.name} was drafted from this Purchase Order.",
                        indicator="green", alert=True)
    except Exception:
        frappe.log_error(title=f"IPSOL inter-company Sales Order for {doc.name} failed")
        frappe.msgprint("The inter-company Sales Order could not be drafted automatically; "
                        "use Create > Inter Company Order on this Purchase Order.", indicator="orange", alert=True)


# ------------------------------------------------------ LC reminders
def daily_lc_reminders():
    """14 and 5 days before an LC's latest shipment date and expiry date."""
    from ipsol_comms.services.quotation import _approvers, _todo

    today = getdate(nowdate())
    lcs = frappe.get_all("Letter of Credit",
                         filters={"status": ["in", ["Received", "Amendment Requested", "Amended"]]},
                         fields=["name", "sales_order", "customer", "latest_shipment_date", "expiry_date",
                                 "reminders_sent", "owner"], limit=1000)
    for lc in lcs:
        sent = set(filter(None, (lc.reminders_sent or "").split(",")))
        changed = False
        for label, date in (("shipment", lc.latest_shipment_date), ("expiry", lc.expiry_date)):
            if not date:
                continue
            left = (getdate(date) - today).days
            for days in LC_REMINDER_DAYS:
                key = f"{label}{days}"
                if left <= days and key not in sent and left >= 0:
                    text = (f"LC {lc.name} ({lc.customer}): {'latest shipment' if label == 'shipment' else 'expiry'} "
                            f"date {date} is in {left} day(s).")
                    users = {lc.owner}
                    if lc.sales_order:
                        users.add(frappe.db.get_value("Sales Order", lc.sales_order, "owner"))
                    users.update(_approvers())
                    for user in filter(None, users):
                        _todo(user, frappe._dict(name=lc.name), text)
                    sent.add(key)
                    changed = True
        if changed:
            frappe.db.set_value("Letter of Credit", lc.name, "reminders_sent", ",".join(sorted(sent)),
                                update_modified=False)
    frappe.db.commit()


# ----------------------------------------------------------- inter-company
INTERNAL_PARTIES = {
    # company that buys -> (internal supplier name, company it represents, payable account name)
    "IPSOL": ("NIKEON GENERAL TRADING - FZCO", "NGT", "Inter-company Payable - NIKEON"),
}
INTERNAL_CUSTOMERS = {
    # company that sells -> (internal customer name, company it represents, receivable account name)
    "NGT": ("IPSOL INTERNATIONAL (PRIVATE) LIMITED", "IPSOL", "Inter-company Receivable - IPSOL"),
}


def _company(abbr):
    return frappe.db.get_value("Company", {"abbr": abbr}, "name")


def _leaf(doctype, parent_field, preferred=None):
    if preferred and frappe.db.exists(doctype, {"name": preferred, "is_group": 0}):
        return preferred
    return frappe.db.get_value(doctype, {"is_group": 0}, "name")


def ensure_internal_parties():
    """NIKEON is IPSOL's internal supplier and IPSOL is NIKEON's internal customer
    (both in USD on the inter-company accounts), so ERPNext links their orders
    and invoices across the two companies."""
    for buyer_abbr, (supplier_name, rep_abbr, payable) in INTERNAL_PARTIES.items():
        buyer, rep = _company(buyer_abbr), _company(rep_abbr)
        if not buyer or not rep or frappe.db.exists("Supplier", {"represents_company": rep,
                                                                 "is_internal_supplier": 1}):
            continue
        account = frappe.db.get_value("Account", {"account_name": payable, "company": buyer}, "name")
        group = _leaf("Supplier Group", "parent_supplier_group",
                      frappe.db.get_single_value("Buying Settings", "supplier_group"))
        doc = frappe.get_doc({"doctype": "Supplier", "supplier_name": supplier_name, "supplier_group": group,
                              "supplier_type": "Company", "is_internal_supplier": 1, "represents_company": rep,
                              "default_currency": "USD", "companies": [{"company": buyer}],
                              "accounts": [{"company": buyer, "account": account}] if account else []})
        doc.insert(ignore_permissions=True)
    for seller_abbr, (customer_name, rep_abbr, receivable) in INTERNAL_CUSTOMERS.items():
        seller, rep = _company(seller_abbr), _company(rep_abbr)
        if not seller or not rep or frappe.db.exists("Customer", {"represents_company": rep,
                                                                  "is_internal_customer": 1}):
            continue
        account = frappe.db.get_value("Account", {"account_name": receivable, "company": seller}, "name")
        group = _leaf("Customer Group", "parent_customer_group",
                      frappe.db.get_single_value("Selling Settings", "customer_group"))
        territory = _leaf("Territory", "parent_territory", "Pakistan") or \
            _leaf("Territory", "parent_territory", frappe.db.get_single_value("Selling Settings", "territory"))
        doc = frappe.get_doc({"doctype": "Customer", "customer_name": customer_name, "customer_type": "Company",
                              "customer_group": group, "territory": territory, "is_internal_customer": 1,
                              "represents_company": rep, "default_currency": "USD",
                              "companies": [{"company": seller}],
                              "accounts": [{"company": seller, "account": account}] if account else []})
        doc.insert(ignore_permissions=True)


@frappe.whitelist()
def proforma_pdf(sales_order):
    """The submitted order's Proforma Invoice as a PDF on the company letter head,
    attached to the Sales Order, ready to send from the case conversation."""
    from ipsol_comms.services.quotation import company_letter_head, quotation_number

    doc = frappe.get_doc("Sales Order", sales_order)
    if not frappe.has_permission("Sales Order", "read", doc=doc):
        frappe.throw("Not permitted", frappe.PermissionError)
    if doc.docstatus != 1 or not doc.get("custom_pi_no"):
        frappe.throw("Submit the Sales Order first: the Proforma Invoice number is given on submit.")
    number = quotation_number(doc.custom_pi_no)
    file_name = f"{number}.pdf"
    existing = frappe.get_all("File", filters={"attached_to_doctype": "Sales Order", "attached_to_name": doc.name,
                                               "file_name": file_name}, pluck="name", limit=1)
    opportunity = _opportunity(doc)
    if existing:
        return {"name": existing[0], "file_name": file_name, "number": number, "opportunity": opportunity}
    pdf = frappe.get_print("Sales Order", doc.name, print_format="IPSOL Proforma Invoice", doc=doc, as_pdf=True,
                           letterhead=company_letter_head(doc.company))
    file = frappe.get_doc({"doctype": "File", "file_name": file_name, "attached_to_doctype": "Sales Order",
                           "attached_to_name": doc.name, "is_private": 1, "content": pdf})
    file.insert(ignore_permissions=True)
    return {"name": file.name, "file_name": file_name, "number": number, "opportunity": opportunity}
