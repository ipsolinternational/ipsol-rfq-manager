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
    existing = frappe.get_all("Purchase Order Item", filters={"supplier_quotation_item":["in",list(selected)],"parenttype":"Purchase Order","docstatus":["<",2]}, pluck="parent")
    if existing:
        frappe.throw("A non-cancelled Purchase Order already exists for selected supplier items. Review existing orders before proceeding.")
    order.run_method("calculate_taxes_and_totals")
    return order.as_dict()

@frappe.whitelist()
def prepare_sales_order(quotation):
    doc = frappe.get_doc("Quotation", quotation)
    doc.check_permission("read")
    if doc.docstatus != 1 or not frappe.has_permission("Sales Order", "create"):
        frappe.throw("Submitted quotation and Sales Order creation permission required.")
    from erpnext.selling.doctype.quotation.quotation import make_sales_order
    existing = frappe.get_all("Sales Order Item", filters={"prevdoc_docname":quotation,"parenttype":"Sales Order","docstatus":["<",2]}, pluck="parent")
    if existing:
        frappe.throw("A non-cancelled Sales Order already exists for this quotation. Review existing orders before proceeding.")
    return make_sales_order(quotation).as_dict()


def validate_unique_source(doc, method=None):
    if not frappe.conf.get("ipsol_v13_order_guard"):
        return
    if doc.docstatus == 2:
        return
    is_sales = doc.doctype == "Sales Order"
    source_field = "prevdoc_docname" if is_sales else "supplier_quotation_item"
    source_dt = "Quotation" if is_sales else "Supplier Quotation Item"
    sources = sorted({row.get(source_field) for row in doc.items if row.get(source_field)})
    for source in sources:
        frappe.db.get_value(source_dt, source, "name", for_update=True)
        existing = frappe.get_all(doc.doctype+" Item", filters={source_field:source,"parenttype":doc.doctype,"parent":["!=",doc.name or ""],"docstatus":["<",2]}, pluck="parent", limit_page_length=1)
        if existing:
            frappe.throw("A non-cancelled order already uses this source. Review the existing order before proceeding.")
