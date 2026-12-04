import frappe

FIELDS = ("ipsol_secondary_group_" + str(i) for i in range(1, 10))
FIELDS = tuple(FIELDS)

def validate(doc, method=None):
    from ipsol_rfq_manager.intelligence_math import number
    if doc.get("custom_supplier_rating") not in (None, ""):
        rating = number(doc.custom_supplier_rating)
        if rating is None or not 0 <= rating <= 5:
            frappe.throw("Management Rating must be a finite number between 0 and 5.")
    groups = [doc.get("supplier_group")] + [doc.get(f) for f in FIELDS]
    groups = [g for g in groups if g]
    if len(groups) != len(set(groups)):
        frappe.throw("Supplier product groups must be unique.")
    for group in groups:
        if not frappe.db.exists("Supplier Group", group):
            frappe.throw("Invalid supplier group.")

@frappe.whitelist()
def get_classification(supplier):
    doc = frappe.get_doc("Supplier", supplier)
    doc.check_permission("read")
    return {f: doc.get(f) for f in ("supplier_group", *FIELDS, "ipsol_verification", "ipsol_product_notes")}

@frappe.whitelist()
def save_classification(supplier, values, reason, rfq):
    if not reason or not reason.strip():
        frappe.throw("Enter a reason for the change.")
    source = frappe.get_doc("Request for Quotation", rfq)
    source.check_permission("read")
    if not any(r.supplier == supplier for r in source.suppliers):
        frappe.throw("Supplier is not on this RFQ.")
    doc = frappe.get_doc("Supplier", supplier)
    doc.check_permission("write")
    values = frappe.parse_json(values)
    allowed = ("supplier_group", *FIELDS, "ipsol_verification", "ipsol_product_notes")
    before = {f: doc.get(f) for f in allowed}
    for f in allowed:
        if f in values:
            doc.set(f, values[f])
    doc.save()
    from frappe.utils import escape_html
    doc.add_comment("Comment", text=escape_html(
        "Classification update from " + rfq + ": " + reason + "\nBefore: " +
        frappe.as_json(before) + "\nAfter: " + frappe.as_json({f: doc.get(f) for f in allowed})))
    return get_classification(supplier)
