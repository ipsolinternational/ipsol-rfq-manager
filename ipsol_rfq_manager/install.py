from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

def ensure_fields():
    create_custom_fields({
        "Request for Quotation Supplier": [
            {"fieldname": "ipsol_dispatch_state", "label": "Dispatch State", "fieldtype": "Select",
             "options": "\nPending\nQueued\nFailed", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "ipsol_communication", "label": "Email Communication", "fieldtype": "Link",
             "options": "Communication", "read_only": 1, "allow_on_submit": 1},
        ],
    }, update=True)
