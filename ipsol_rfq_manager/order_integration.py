import frappe

@frappe.whitelist()
def prepare_purchase_order(costing, supplier_quotation):
    import json
    record = frappe.get_doc("IPSOL Confidential Costing", costing)
    record.check_permission("read")
    quotation = frappe.get_doc("Quotation", record.quotation)
    quotation.check_permission("read")
    if quotation.docstatus != 1:
        frappe.throw("Submit the customer quotation first.")
    snapshot = json.loads(record.costing_snapshot)
    selected = {r["item_row"] for r in snapshot["selected_offers"] if r["quotation"] == supplier_quotation}
    if not selected:
        frappe.throw("Supplier offer was not selected in this costing.")
    source = frappe.get_doc("Supplier Quotation", supplier_quotation)
    source.check_permission("read")
    if source.docstatus != 1 or source.company != quotation.company:
        frappe.throw("Invalid supplier quotation.")
    if not frappe.has_permission("Purchase Order", "create"):
        frappe.throw("Purchase Order creation permission required.")
    from erpnext.buying.doctype.supplier_quotation.supplier_quotation import make_purchase_order
    order = make_purchase_order(supplier_quotation)
    order.set("items", [i for i in order.items if i.get("supplier_quotation_item") in selected])
    if not order.items:
        frappe.throw("No mapped selected items. Check supplier quotation item references.")
    return order.as_dict()

@frappe.whitelist()
def prepare_sales_order(quotation):
    doc = frappe.get_doc("Quotation", quotation)
    doc.check_permission("read")
    if doc.docstatus != 1 or not frappe.has_permission("Sales Order", "create"):
        frappe.throw("Submitted quotation and Sales Order creation permission required.")
    from erpnext.selling.doctype.quotation.quotation import make_sales_order
    return make_sales_order(quotation).as_dict()
