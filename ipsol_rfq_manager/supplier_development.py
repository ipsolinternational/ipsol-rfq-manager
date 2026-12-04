import frappe
from frappe.utils import validate_email_address

STATUSES = ("Will Quote", "Quotation Received", "Technical Clarification", "No Stock", "No Quote", "Not Our Product", "Invalid Email", "Discontinued Product", "Do Not Contact")

def context(rfq, supplier):
    doc = frappe.get_doc("Request for Quotation", rfq)
    doc.check_permission("read")
    row = next((r for r in doc.suppliers if r.supplier == supplier), None)
    if not row:
        frappe.throw("Supplier is not on this RFQ.")
    return doc, row

@frappe.whitelist()
def set_response(rfq, supplier, status):
    doc, row = context(rfq, supplier)
    doc.check_permission("write")
    if status not in STATUSES or doc.docstatus == 2:
        frappe.throw("Invalid response status or cancelled RFQ.")
    quotation = None
    if status == "Quotation Received":
        if doc.docstatus != 1:
            frappe.throw("Submit the RFQ before recording a supplier quotation.")
        # Serialize repeated requests for the same RFQ supplier.
        frappe.db.get_value(row.doctype, row.name, "name", for_update=True)
        from erpnext.buying.doctype.request_for_quotation.request_for_quotation import make_supplier_quotation_from_rfq
        existing = frappe.get_all("Supplier Quotation Item", filters={"request_for_quotation": rfq}, pluck="parent")
        matches = frappe.get_all("Supplier Quotation", filters={"name": ["in", list(set(existing))], "supplier": supplier, "docstatus": ["<", 2]}, pluck="name") if existing else []
        if matches:
            quotation = frappe.get_doc("Supplier Quotation", matches[0])
            quotation.check_permission("read")
        else:
            quotation = make_supplier_quotation_from_rfq(rfq, for_supplier=supplier)
            quotation.check_permission("create")
            quotation.ignore_pricing_rule = 1
            for item in quotation.items:
                item.rate = 0
                item.price_list_rate = 0
            quotation.insert()
        if quotation.docstatus == 0:
            sync_offer_attachments(rfq, supplier, quotation.name)
    frappe.db.set_value(row.doctype, row.name, "ipsol_response_status", status)
    doc.add_comment("Comment", text="Supplier response: " + frappe.utils.escape_html(supplier) + " — " + status)
    return {"supplier_quotation": quotation.name if quotation else None}

@frappe.whitelist()
def correct_email(rfq, supplier, email):
    context(rfq, supplier)
    email = (email or "").strip()
    validate_email_address(email, throw=True)
    if "," in email or ";" in email or "\n" in email:
        frappe.throw("Enter one email address.")
    doc = frappe.get_doc("Supplier", supplier)
    doc.check_permission("write")
    old = doc.email_id
    doc.email_id = email
    doc.save()
    doc.add_comment("Comment", text=frappe.utils.escape_html("Email correction from " + rfq + ": " + (old or "") + " -> " + email))

@frappe.whitelist()
def performance(rfq, supplier):
    context(rfq, supplier)
    frappe.get_doc("Supplier", supplier).check_permission("read")
    names = frappe.get_list("Request for Quotation", filters={"docstatus":1}, pluck="name", limit_page_length=0)
    rows = frappe.get_all("Request for Quotation Supplier", filters={"supplier":supplier,"parent":["in",names],"parenttype":"Request for Quotation"}, fields=["parent","ipsol_dispatch_state","ipsol_response_status"]) if names else []
    tracked = {r.parent for r in rows if r.ipsol_dispatch_state == "Queued"}
    replies = {r.parent for r in rows if r.ipsol_response_status and r.ipsol_response_status != "Invalid Email"}
    quotes = {r.parent for r in rows if r.ipsol_response_status == "Quotation Received"}
    return {"submitted_rfqs":len({r.parent for r in rows}),"queued_rfqs":len(tracked),"recorded_responses":len(replies),"recorded_quotations":len(quotes)}

@frappe.whitelist()
def email_health(rfq, supplier):
    context(rfq, supplier)
    doc = frappe.get_doc("Supplier", supplier)
    doc.check_permission("read")
    from ipsol_rfq_manager.rejections import blocked
    email = (doc.email_id or "").strip()
    return {"email":email,"status":"Permanently rejected" if blocked(email) else ("No known permanent rejection" if email and validate_email_address(email, throw=False) else "Missing or invalid email")}


@frappe.whitelist()
def quotation_links(rfq, supplier):
    context(rfq, supplier)
    parents = frappe.get_all("Supplier Quotation Item", filters={"request_for_quotation": rfq, "parenttype": "Supplier Quotation"}, pluck="parent")
    return frappe.get_list("Supplier Quotation", filters={"name": ["in", list(set(parents))], "supplier": supplier}, fields=["name", "docstatus"], limit_page_length=0) if parents else []

@frappe.whitelist()
def attach_offer_email(rfq, supplier, quotation, communication):
    context(rfq, supplier)
    allowed = {r.name for r in quotation_links(rfq, supplier)}
    if quotation not in allowed:
        frappe.throw("Quotation does not belong to this RFQ supplier.")
    quote = frappe.get_doc("Supplier Quotation", quotation)
    quote.check_permission("write")
    if quote.docstatus != 0:
        frappe.throw("Attach source documents to a draft quotation.")
    comm = frappe.get_doc("Communication", communication)
    comm.check_permission("read")
    if comm.reference_doctype != "Request for Quotation" or comm.reference_name != rfq or comm.sent_or_received != "Received":
        frappe.throw("Link the incoming communication to this RFQ first.")
    if comm.get("custom_rfq_supplier") != supplier:
        frappe.throw("Explicitly link the communication to the correct supplier first.")
    files = frappe.get_list("File", filters={"attached_to_doctype":"Communication","attached_to_name":communication}, pluck="name", limit_page_length=0)
    count = 0
    for name in files:
        source = frappe.get_doc("File", name)
        source.check_permission("read")
        if frappe.db.exists("File", {"attached_to_doctype":"Supplier Quotation","attached_to_name":quotation,"file_url":source.file_url}):
            continue
        copy = frappe.copy_doc(source)
        copy.attached_to_doctype = "Supplier Quotation"
        copy.attached_to_name = quotation
        copy.attached_to_field = None
        copy.insert()
        count += 1
    quote.add_comment("Comment", text="Source communication: " + frappe.utils.escape_html(communication))
    return {"attached":count}


@frappe.whitelist()
def sync_offer_attachments(rfq, supplier, quotation):
    context(rfq, supplier)
    quote = frappe.get_doc("Supplier Quotation", quotation)
    quote.check_permission("write")
    if quote.docstatus != 0 or quote.supplier != supplier or not any(i.request_for_quotation == rfq for i in quote.items):
        frappe.throw("Select a matching draft supplier quotation.")
    if not frappe.get_meta("Communication").has_field("custom_rfq_supplier"):
        return {"attached": 0, "warning": "Supplier communication link field is missing."}
    messages = frappe.get_list("Communication", filters={
        "reference_doctype": "Request for Quotation", "reference_name": rfq,
        "sent_or_received": "Received", "custom_rfq_supplier": supplier
    }, pluck="name", limit_page_length=0)
    count = 0
    for name in messages:
        count += attach_offer_email(rfq, supplier, quotation, name)["attached"]
    return {"attached": count}
