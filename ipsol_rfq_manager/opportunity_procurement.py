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
