"""Operational overview, filtered before aggregation by each user's permissions."""
from collections import defaultdict
import frappe
from frappe.utils import getdate, today
from ipsol_rfq_manager.intelligence_math import number
from ipsol_rfq_manager.reporting import download

SPECS = {
    "Opportunity": ("transaction_date", "party_name", "opportunity_amount", "base_opportunity_amount", "Opportunity Item"),
    "Request for Quotation": ("transaction_date", None, None, None, "Request for Quotation Item"),
    "Supplier Quotation": ("transaction_date", "supplier", "grand_total", "base_grand_total", "Supplier Quotation Item"),
    "Quotation": ("transaction_date", "party_name", "grand_total", "base_grand_total", "Quotation Item"),
    "Sales Order": ("transaction_date", "customer", "grand_total", "base_grand_total", "Sales Order Item"),
    "Purchase Order": ("transaction_date", "supplier", "grand_total", "base_grand_total", "Purchase Order Item"),
    "IPSOL Sales Activity": ("creation", None, None, None, None),
    "IPSOL Shipment": ("creation", "supplier", None, None, "IPSOL Shipment Item"),
    "IPSOL Intercompany Deal": ("creation", None, None, None, None),
}


def _filters(values):
    values = frappe.parse_json(values) if isinstance(values, str) else values or {}
    if not isinstance(values, dict):
        frappe.throw("Invalid dashboard filters.")
    allowed = {"company", "owner", "employee", "customer", "supplier", "item_group", "from_date", "to_date"}
    if set(values) - allowed:
        frappe.throw("Unknown dashboard filter.")
    values = {k: v for k, v in values.items() if v}
    for dt, key in (("Company", "company"), ("Customer", "customer"), ("Supplier", "supplier"), ("Item Group", "item_group"), ("Employee", "employee")):
        if values.get(key):
            doc = frappe.get_doc(dt, values[key])
            doc.check_permission("read")
            if key == "employee":
                if not doc.user_id:
                    frappe.throw("The selected Employee has no linked ERPNext User.")
                values["owner"] = doc.user_id
    if values.get("from_date") and values.get("to_date") and getdate(values["from_date"]) > getdate(values["to_date"]):
        frappe.throw("From date must be before To date.")
    return values


def _records(doctype, spec, filters):
    if not frappe.db.exists("DocType", doctype) or not frappe.has_permission(doctype, "read"):
        return []
    date_field, party, amount, base_amount, child = spec
    meta = frappe.get_meta(doctype)
    if not meta.has_field(date_field) and date_field != "creation": date_field = "creation"
    query = [[doctype, "docstatus", "<", 2]]
    or_filters = None
    if filters.get("company"):
        if meta.has_field("company"):
            query.append([doctype, "company", "=", filters["company"]])
        elif doctype == "IPSOL Intercompany Deal":
            # A deal is shown only if the user can read both companies; its custom
            # permission hook enforces this for list and form access.
            or_filters = [[doctype, "selling_company", "=", filters["company"]], [doctype, "buying_company", "=", filters["company"]]]
        else:
            return []
    if filters.get("owner"): query.append([doctype, "owner", "=", filters["owner"]])
    if filters.get("from_date"): query.append([doctype, date_field, ">=", filters["from_date"]])
    if filters.get("to_date"):
        end = filters["to_date"] + " 23:59:59" if date_field == "creation" else filters["to_date"]
        query.append([doctype, date_field, "<=", end])
    for field in ("customer", "supplier"):
        value = filters.get(field)
        if not value: continue
        if meta.has_field(field): query.append([doctype, field, "=", value])
        elif field == "customer" and doctype in ("Opportunity", "Quotation"):
            query.extend([[doctype, "opportunity_from" if doctype == "Opportunity" else "quotation_to", "=", "Customer"],
                          [doctype, "party_name", "=", value]])
        elif field == "supplier" and doctype == "Request for Quotation":
            query.append(["Request for Quotation Supplier", "supplier", "=", value])
        else:
            return []  # No inferred cross-party association on unrelated records.
    if filters.get("item_group"):
        if not child: return []
        child_meta = frappe.get_meta(child)
        if child_meta.has_field("item_group"):
            query.append([child, "item_group", "=", filters["item_group"]])
        else:
            items = frappe.get_list("Item", filters={"item_group": filters["item_group"]}, pluck="name", limit_page_length=2001)
            if len(items) > 2000: frappe.throw("Item group contains over 2,000 items; choose a narrower group.")
            if not items: return []
            query.append([child, "item_code", "in", items])
    names = frappe.get_list(doctype, filters=query, or_filters=or_filters, fields=["name"], distinct=True,
                            order_by=date_field + " desc, name desc", limit_page_length=1001)
    if len(names) > 1000:
        frappe.throw("More than 1,000 " + doctype + " records match. Narrow the filters before viewing or exporting.")
    result = []
    for entry in names:
        doc = frappe.get_doc(doctype, entry.name)
        doc.check_permission("read")
        company = doc.get("company") or doc.get("selling_company")
        currency = doc.get("currency")
        if not currency and company: currency = frappe.db.get_value("Company", company, "default_currency")
        result.append(dict(doctype=doctype, name=doc.name, company=company,
                           party=doc.get(party) if party else doc.get("party_name"), owner=doc.owner,
                           date=str(doc.get(date_field) or ""), status=doc.get("status") or ("Submitted" if doc.docstatus else "Draft"),
                           currency=currency, amount=number(doc.get(amount)) if amount else None,
                           base_currency=frappe.db.get_value("Company", company, "default_currency") if company else None,
                           base_amount=number(doc.get(base_amount)) if base_amount else None,
                           docstatus=doc.docstatus))
    return result


@frappe.whitelist()
def overview(filters=None):
    frappe.get_doc("IPSOL Management Dashboard").check_permission("read")
    filters = _filters(filters)
    records, counts, totals = [], {}, defaultdict(float)
    for doctype, spec in SPECS.items():
        rows = _records(doctype, spec, filters)
        counts[doctype] = {"total": len(rows), "draft": sum(r["docstatus"] == 0 for r in rows)}
        records.extend(rows)
        for row in rows:
            if row["base_amount"] is not None and row["company"]:
                totals[(row["doctype"], row["company"], row["base_currency"])]+=row["base_amount"]
    return {"as_of": today(), "counts": counts, "records": records,
            "totals": [{"doctype": k[0], "company": k[1], "currency": k[2], "amount": round(v, 2)} for k, v in sorted(totals.items())],
            "note": "Totals are separated by company, currency and document type. Each stage represents different activity; do not add quote and order totals together."}


@frappe.whitelist()
def export(filters=None, format="xlsx"):
    data = overview(filters)
    columns = [("doctype", "Document Type"), ("name", "Document"), ("company", "Company"), ("party", "Customer / Supplier"),
               ("owner", "Employee User"), ("date", "Date"), ("status", "Status"), ("currency", "Currency"),
               ("amount", "Document Total"), ("base_currency", "Company Currency"), ("base_amount", "Company Total")]
    download("Management Dashboard", columns, data["records"], format, data["note"])
