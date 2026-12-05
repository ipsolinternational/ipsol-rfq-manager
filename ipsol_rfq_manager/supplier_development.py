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
        from erpnext.buying.doctype.request_for_quotation.request_for_quotation import make_supplier_quotation
        existing = frappe.get_all("Supplier Quotation Item", filters={"request_for_quotation": rfq}, pluck="parent")
        matches = frappe.get_all("Supplier Quotation", filters={"name": ["in", list(set(existing))], "supplier": supplier, "docstatus": ["<", 2]}, pluck="name") if existing else []
        if matches:
            quotation = frappe.get_doc("Supplier Quotation", matches[0])
            quotation.check_permission("read")
        else:
            quotation = make_supplier_quotation(rfq, supplier)
            quotation.check_permission("create")
            for item in quotation.items:
                item.rate = 0
            quotation.insert()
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
