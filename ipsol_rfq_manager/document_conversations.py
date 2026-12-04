import frappe

ALLOWED = {"Lead","Sales Order","Delivery Note","Sales Invoice","Supplier Quotation","Purchase Order","Purchase Receipt","Purchase Invoice"}

def check(doctype, name):
    if doctype not in ALLOWED:
        frappe.throw("Unsupported conversation document.")
    frappe.get_doc(doctype, name).check_permission("read")

@frappe.whitelist()
def headers(doctype, name, start=0):
    check(doctype,name)
    return frappe.get_list("Communication", filters={"reference_doctype":doctype,"reference_name":name,"communication_medium":"Email"}, fields=["name","subject","sender","sent_or_received","creation"], order_by="creation desc, name desc",limit_start=max(0,int(start)),limit_page_length=50)

@frappe.whitelist()
def message(doctype,name,communication):
    check(doctype,name)
    doc=frappe.get_doc("Communication",communication)
    doc.check_permission("read")
    if doc.reference_doctype != doctype or doc.reference_name != name or doc.communication_medium != "Email":
        frappe.throw("Email is not linked to this document.")
    result=doc.as_dict()
    result["files"]=frappe.get_list("File",filters={"attached_to_doctype":"Communication","attached_to_name":communication},fields=["name","file_name"],limit_page_length=0)
    return result
