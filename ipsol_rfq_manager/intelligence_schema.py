"""Versioned definitions for internal intelligence and reporting screens."""
import frappe


def _ensure(name, fields, permissions, single=False):
    if frappe.db.exists("DocType", name):
        doc = frappe.get_doc("DocType", name)
        if not doc.custom:
            frappe.throw(name + " is already a standard DocType. Resolve that schema ownership before upgrading.")
        # Upgrade our fields in place without removing local customizations or roles.
        current = {f.fieldname: f for f in doc.fields}
        for field in fields:
            if field["fieldname"] in current:
                current[field["fieldname"]].update(field)
            else:
                doc.append("fields", field)
        doc.save(ignore_permissions=True)
    else:
        frappe.get_doc(dict(doctype="DocType", name=name, module="IPSOL RFQ Manager", custom=1,
                            autoname="hash", issingle=int(single), track_changes=1,
                            fields=fields, permissions=permissions)).insert(ignore_permissions=True)
    frappe.clear_cache(doctype=name)


def ensure_schema():
    purchase = [{"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1},
                {"role": "Purchase Manager", "read": 1, "write": 1, "create": 1, "report": 1, "export": 1},
                {"role": "Purchase User", "read": 1, "report": 1}]
    _ensure("IPSOL Supplier Certificate", [
        {"fieldname": "company", "label": "Company", "fieldtype": "Link", "options": "Company", "reqd": 1, "in_list_view": 1},
        {"fieldname": "supplier", "label": "Supplier", "fieldtype": "Link", "options": "Supplier", "reqd": 1, "in_list_view": 1},
        {"fieldname": "certificate_type", "label": "Certificate / Qualification", "fieldtype": "Data", "reqd": 1, "in_list_view": 1},
        {"fieldname": "certificate_number", "label": "Certificate Number", "fieldtype": "Data"},
        {"fieldname": "issued_on", "label": "Issued On", "fieldtype": "Date"},
        {"fieldname": "expires_on", "label": "Expires On", "fieldtype": "Date", "reqd": 1, "in_list_view": 1},
        {"fieldname": "certificate_file", "label": "Certificate File", "fieldtype": "Attach"},
        {"fieldname": "verification_status", "label": "Review", "fieldtype": "Select", "options": "Unreviewed\nVerified\nRejected", "default": "Unreviewed", "in_list_view": 1},
        {"fieldname": "review_notes", "label": "Review Notes", "fieldtype": "Small Text"},
    ], purchase)
    _ensure("IPSOL Supplier Capability", [
        {"fieldname": "company", "label": "Company", "fieldtype": "Link", "options": "Company", "reqd": 1},
        {"fieldname": "supplier", "label": "Supplier", "fieldtype": "Link", "options": "Supplier", "reqd": 1, "in_list_view": 1},
        {"fieldname": "item_code", "label": "Item", "fieldtype": "Link", "options": "Item", "in_list_view": 1},
        {"fieldname": "item_group", "label": "Item Group", "fieldtype": "Link", "options": "Item Group", "in_list_view": 1},
        {"fieldname": "brand", "label": "Brand", "fieldtype": "Link", "options": "Brand"},
        {"fieldname": "manufacturer", "label": "Manufacturer", "fieldtype": "Data"},
        {"fieldname": "verified", "label": "Capability Verified", "fieldtype": "Check"},
        {"fieldname": "notes", "label": "Capability Evidence / Restrictions", "fieldtype": "Small Text"},
    ], purchase)
    _ensure("IPSOL Supplier Intelligence", [{"fieldname": "dashboard", "label": "Supplier Intelligence", "fieldtype": "HTML"}], purchase, single=True)
    _ensure("IPSOL Management Dashboard", [{"fieldname": "dashboard", "label": "Management Dashboard", "fieldtype": "HTML"}],
            [{"role": role, "read": 1, "write": int(role == "System Manager")} for role in
             ("System Manager", "Sales Manager", "Purchase Manager", "Accounts Manager")], single=True)
