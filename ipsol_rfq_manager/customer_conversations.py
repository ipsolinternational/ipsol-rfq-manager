import frappe

def deal_context(doctype, name):
    if doctype not in ("Opportunity", "Quotation"):
        frappe.throw("Unsupported conversation document.")
    doc = frappe.get_doc(doctype, name)
    doc.check_permission("read")
    opportunity = name if doctype == "Opportunity" else doc.get("opportunity")
    if opportunity:
        frappe.get_doc("Opportunity", opportunity).check_permission("read")
    quotations = frappe.get_list("Quotation", filters={"opportunity": opportunity}, pluck="name", limit_page_length=0) if opportunity else [name]
    return opportunity, quotations

def linked_filters(opportunity, quotations):
    filters = []
    if opportunity:
        filters.append({"reference_doctype":"Opportunity","reference_name":opportunity})
        if frappe.get_meta("Communication").has_field("custom_deal_opportunity"):
            filters.append({"custom_deal_opportunity":opportunity})
    if quotations:
        filters.append({"reference_doctype":"Quotation","reference_name":["in", quotations]})
    return filters

@frappe.whitelist()
def headers(doctype, name, start=0, page_length=50):
    opportunity, quotations = deal_context(doctype, name)
    start = max(0, int(start))
    page_length = max(1, min(100, int(page_length)))
    fields = ["name","subject","sender","recipients","communication_date","creation","sent_or_received","has_attachment","reference_doctype","reference_name"]
    if frappe.get_meta("Communication").has_field("custom_customer_read"):
        fields.append("custom_customer_read")
    unique = {}
    for filters in linked_filters(opportunity, quotations):
        filters["communication_medium"] = "Email"
        for row in frappe.get_list("Communication", filters=filters, fields=fields, order_by="creation desc, name desc", limit_page_length=start+page_length+1):
            if row.reference_doctype != "Request for Quotation":
                unique[row.name] = row
    rows = sorted(unique.values(), key=lambda r:(r.creation,r.name), reverse=True)
    return {"rows":rows[start:start+page_length],"has_more":len(rows)>start+page_length}

@frappe.whitelist()
def message(doctype, name, communication):
    opportunity, quotations = deal_context(doctype, name)
    doc = frappe.get_doc("Communication", communication)
    doc.check_permission("read")
    linked = (doc.reference_doctype == "Opportunity" and doc.reference_name == opportunity) or (doc.reference_doctype == "Quotation" and doc.reference_name in quotations) or (opportunity and doc.get("custom_deal_opportunity") == opportunity)
    if not linked or doc.reference_doctype == "Request for Quotation" or doc.communication_medium != "Email":
        frappe.throw("Email is not linked to this customer conversation.")
    files = frappe.get_list("File", filters={"attached_to_doctype":"Communication","attached_to_name":communication}, fields=["name","file_name","file_url"], limit_page_length=0)
    return {"content":doc.content,"subject":doc.subject,"files":files}
