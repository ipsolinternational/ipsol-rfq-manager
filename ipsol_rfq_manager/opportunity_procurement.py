import frappe

@frappe.whitelist()
def supplier_offers(opportunity):
    opp = frappe.get_doc("Opportunity", opportunity)
    opp.check_permission("read")
    meta = frappe.get_meta("Request for Quotation")
    fields = [f.fieldname for f in meta.fields if f.fieldtype == "Link" and f.options == "Opportunity"]
    if not fields:
        frappe.throw("Configure an Opportunity link on Request for Quotation first.")
    rfqs = set()
    for field in fields:
        rfqs.update(frappe.get_list("Request for Quotation", filters={field: opportunity, "docstatus": ["<", 2]}, pluck="name", limit_page_length=0))
    if not rfqs:
        return {"rfqs": [], "offers": []}
    parents = frappe.get_all("Supplier Quotation Item", filters={"request_for_quotation": ["in", sorted(rfqs)], "parenttype": "Supplier Quotation"}, pluck="parent")
    offers = frappe.get_list("Supplier Quotation", filters={"name": ["in", sorted(set(parents))], "docstatus": ["<", 2]}, fields=["name", "supplier", "company", "currency", "grand_total", "docstatus", "transaction_date"], limit_page_length=0) if parents else []
    return {"rfqs": sorted(rfqs), "offers": offers}


@frappe.whitelist()
def compare_items(opportunity):
    data = supplier_offers(opportunity)
    rows = []
    for offer in data["offers"]:
        if offer.docstatus != 1:
            continue
        doc = frappe.get_doc("Supplier Quotation", offer.name)
        doc.check_permission("read")
        for item in doc.items:
            if item.request_for_quotation not in data["rfqs"]:
                continue
            rows.append({"quotation": doc.name, "supplier": doc.supplier,
                         "company": doc.company, "currency": doc.currency,
                         "item_row": item.name, "item_code": item.item_code,
                         "description": item.description, "uom": item.uom,
                         "qty": item.qty, "rate": item.rate,
                         "rfq": item.request_for_quotation})
    return rows

@frappe.whitelist()
def create_customer_quotation(opportunity, selections, markup, currency):
    from frappe.utils import flt
    opp = frappe.get_doc("Opportunity", opportunity)
    opp.check_permission("read")
    if not frappe.has_permission("Quotation", "create"):
        frappe.throw("Quotation creation permission required.")
    markup = flt(markup)
    if not 0 <= markup <= 100:
        frappe.throw("Markup must be between 0 and 100 percent.")
    selected = frappe.parse_json(selections)
    if not isinstance(selected, list) or not selected or len(selected) != len(set(selected)):
        frappe.throw("Select unique supplier quotation items.")
    available = {r["item_row"]: r for r in compare_items(opportunity)}
    if any(key not in available for key in selected):
        frappe.throw("Select submitted offers belonging to this Opportunity.")
    rows = [available[key] for key in selected]
    if any(r["company"] != opp.company or r["currency"] != currency or r["rate"] <= 0 for r in rows):
        frappe.throw("Offers must have positive prices and match the Opportunity company and selected currency.")
    from erpnext.crm.doctype.opportunity.opportunity import make_quotation
    doc = make_quotation(opportunity)
    doc.set("items", [])
    for r in rows:
        doc.append("items", {"item_code": r["item_code"], "description": r["description"],
                             "qty": r["qty"], "uom": r["uom"], "rate": r["rate"] * (1 + markup / 100)})
    doc.currency = currency
    doc.ignore_pricing_rule = 1
    # Return an unsaved document for review, not an automatically submitted offer.
    return doc.as_dict()
