"""A native Desk workspace linking the installed workflow screens."""
import json
import frappe


def ensure_workspace():
    name = "IPSOL Trading"
    if frappe.db.exists("Workspace", name):
        return  # A team's customized workspace layout belongs to that team.
    shortcuts = [
        ("Opportunities", "Opportunity"), ("Requests for Quotation", "Request for Quotation"),
        ("Supplier Quotations", "Supplier Quotation"), ("Customer Quotations", "Quotation"),
        ("Sales Orders", "Sales Order"), ("Purchase Orders", "Purchase Order"),
        ("Confidential Costings", "IPSOL Confidential Costing"), ("Actual Costs", "IPSOL Actual Cost"),
        ("Sales and Procurement Activities", "IPSOL Sales Activity"), ("Shipment Tracking", "IPSOL Shipment"),
        ("Supplier Price Intelligence", "IPSOL Supplier Price Intelligence"), ("Supplier Intelligence", "IPSOL Supplier Intelligence"),
        ("Supplier Certificates", "IPSOL Supplier Certificate"), ("Supplier Capabilities", "IPSOL Supplier Capability"),
        ("Intercompany Trading", "IPSOL Intercompany Deal"), ("Management Dashboard", "IPSOL Management Dashboard"),
    ]
    content = [{"id": "ipsol-title", "type": "header", "data": {"text": "<span class='h4'>IPSOL Trading</span>", "col": 12}}]
    content += [{"id": "ipsol-shortcut-" + str(i), "type": "shortcut", "data": {"shortcut_name": label, "col": 3}} for i, (label, _) in enumerate(shortcuts)]
    frappe.get_doc(dict(doctype="Workspace", label=name, title=name, module="IPSOL RFQ Manager", public=1,
        type="Workspace", icon="buying", content=json.dumps(content),
        shortcuts=[dict(label=label, type="DocType", link_to=dt, doc_view="" if frappe.get_meta(dt).issingle else "List") for label, dt in shortcuts],
        roles=[{"role": role} for role in ("System Manager", "Purchase User", "Purchase Manager", "Sales User", "Sales Manager", "Stock User", "Accounts Manager", "IPSOL Costing User", "IPSOL Costing Manager")]
    )).insert(ignore_permissions=True)
