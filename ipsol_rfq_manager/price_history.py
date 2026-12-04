"""Permission-aware supplier quote and purchase history, with historical FX."""
import frappe
from frappe.utils import getdate
from ipsol_rfq_manager.intelligence_math import number, price_trends
from ipsol_rfq_manager.reporting import download

SOURCES = {"Supplier Quotation": "Supplier Quotation Item", "Purchase Order": "Purchase Order Item"}
MAX_DOCUMENTS = 1000
COLUMNS = [("item_code", "Item"), ("source_type", "Source"), ("name", "Document"),
           ("transaction_date", "Date"), ("supplier", "Supplier"), ("company", "Company"),
           ("qty", "Qty"), ("uom", "UOM"), ("currency", "Currency"), ("rate", "Quoted unit rate"),
           ("net_rate", "Net unit rate"), ("conversion_factor", "Stock conversion"),
           ("stock_uom", "Stock UOM"), ("base_currency", "Company currency"),
           ("base_stock_rate", "Historical net rate / stock unit"), ("exchange_rate", "Recorded FX"),
           ("incoterm", "Incoterm"), ("named_place", "Named place"), ("valid_till", "Valid until"),
           ("rfq", "RFQ"), ("technical_compliance", "Technical review")]


def _inputs(items, company, supplier, from_date, to_date, source_type):
    items = frappe.parse_json(items) if isinstance(items, str) else items
    if not isinstance(items, list) or not 1 <= len(items) <= 100 or any(not isinstance(i, str) or not i.strip() for i in items):
        frappe.throw("Select 1 to 100 item codes.")
    items = list(dict.fromkeys(items))
    for item in items:
        frappe.get_doc("Item", item).check_permission("read")
    for dt, name in (("Company", company), ("Supplier", supplier)):
        if name:
            frappe.get_doc(dt, name).check_permission("read")
    if from_date and to_date and getdate(from_date) > getdate(to_date):
        frappe.throw("From date must be on or before To date.")
    if source_type not in (*SOURCES, "Both"):
        frappe.throw("Choose Supplier Quotation, Purchase Order or Both.")
    return items


@frappe.whitelist()
def search(items, company=None, supplier=None, from_date=None, to_date=None, source_type="Both"):
    items = _inputs(items, company, supplier, from_date, to_date, source_type)
    result, currencies = [], {}
    for doctype, child in SOURCES.items():
        if source_type not in ("Both", doctype) or not frappe.has_permission(doctype, "read"):
            continue
        filters = {"docstatus": 1}
        if company: filters["company"] = company
        if supplier: filters["supplier"] = supplier
        if from_date and to_date: filters["transaction_date"] = ["between", [from_date, to_date]]
        elif from_date: filters["transaction_date"] = [">=", from_date]
        elif to_date: filters["transaction_date"] = ["<=", to_date]
        # Parent permission is applied before any business data is returned.
        docs = frappe.get_list(doctype, filters=filters,
                               or_filters=[[child, "item_code", "in", items]],
                               fields=["name"], distinct=True,
                               order_by="transaction_date desc, name desc", limit_page_length=MAX_DOCUMENTS + 1)
        if len(docs) > MAX_DOCUMENTS:
            frappe.throw("More than 1,000 documents match. Narrow the company, supplier or date range.")
        for entry in docs:
            doc = frappe.get_doc(doctype, entry.name)
            doc.check_permission("read")
            if doc.company not in currencies:
                currencies[doc.company] = frappe.db.get_value("Company", doc.company, "default_currency")
            fx = number(doc.get("conversion_rate"))
            for row in doc.items:
                if row.item_code not in items:
                    continue
                factor = number(row.get("conversion_factor"))
                net = number(row.get("net_rate"), number(row.get("rate")))
                base = number(row.get("base_net_rate"))
                if base is None and fx and net is not None:
                    base = net * fx
                result.append(dict(source_type=doctype, name=doc.name, item_row=row.name,
                                   supplier=doc.supplier, company=doc.company, transaction_date=doc.transaction_date,
                                   currency=doc.currency, base_currency=currencies[doc.company],
                                   item_code=row.item_code, qty=row.qty, uom=row.uom, rate=row.rate, net_rate=net,
                                   conversion_factor=factor, stock_uom=row.get("stock_uom"), exchange_rate=fx,
                                   base_stock_rate=round(base / factor, 8) if base is not None and factor and factor > 0 else None,
                                   incoterm=doc.get("incoterm"), named_place=doc.get("named_place"),
                                   valid_till=doc.get("valid_till"), rfq=row.get("request_for_quotation"),
                                   technical_compliance=row.get("ipsol_technical_compliance") or doc.get("ipsol_technical_compliance")))
    result.sort(key=lambda r: (str(r["transaction_date"]), r["name"], r["item_row"]), reverse=True)
    return result


@frappe.whitelist()
def analyze(items, company=None, supplier=None, from_date=None, to_date=None, source_type="Both", deviation_threshold=30):
    threshold = number(deviation_threshold)
    if threshold is None or threshold <= 0 or threshold > 1000:
        frappe.throw("Deviation threshold must be greater than 0 and at most 1,000 percent.")
    rows = search(items, company, supplier, from_date, to_date, source_type)
    return {"rows": rows, "trends": price_trends(rows, threshold), "method": "Historical median, using recorded FX and stock UOM",
            "note": "Rates exclude allocated landed costs. Company, UOM, specifications, quantity, date and trade terms still require review."}


@frappe.whitelist()
def export(items, company=None, supplier=None, from_date=None, to_date=None, source_type="Both", format="xlsx"):
    rows = search(items, company, supplier, from_date, to_date, source_type)
    download("Supplier Price History", COLUMNS, rows, format,
             "Internal procurement report. Historical net unit prices use the recorded exchange rate; different trade terms are not automatically equivalent.")
