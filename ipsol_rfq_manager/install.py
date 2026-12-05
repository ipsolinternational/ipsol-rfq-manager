from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

def ensure_fields():
    # Also cover app installation and direct installer re-runs. During migrate,
    # before_migrate runs this repair before Frappe's own schema synchronization.
    from ipsol_rfq_manager.conversation_migration import prepare_legacy_read_flags
    prepare_legacy_read_flags()
    create_custom_fields({
        "Request for Quotation Supplier": [
            {"fieldname": "ipsol_dispatch_state", "label": "Dispatch State", "fieldtype": "Select",
             "options": "\nPending\nQueued\nFailed", "read_only": 1, "allow_on_submit": 1},
            {"fieldname": "ipsol_communication", "label": "Email Communication", "fieldtype": "Link",
             "options": "Communication", "read_only": 1, "allow_on_submit": 1},
        ],
    }, update=True)

    create_custom_fields({"Supplier": [
        {"fieldname": "ipsol_classification_section", "label": "Product Classification", "fieldtype": "Section Break", "insert_after": "supplier_group"},
        *[{"fieldname": "ipsol_secondary_group_" + str(i), "label": "Secondary Supplier Group " + str(i), "fieldtype": "Link", "options": "Supplier Group", "insert_after": "ipsol_classification_section" if i == 1 else "ipsol_secondary_group_" + str(i-1)} for i in range(1,10)],
        {"fieldname": "ipsol_verification", "label": "Supplier Verification", "fieldtype": "Select", "options": "Unverified\nVerified\nPreferred\nUnder Review\nBlocked", "default": "Unverified", "insert_after": "ipsol_secondary_group_9"},
        {"fieldname": "ipsol_product_notes", "label": "Product Capability Notes", "fieldtype": "Small Text", "insert_after": "ipsol_verification"}
    ]}, update=True)

    create_custom_fields({"Request for Quotation Supplier": [
        {"fieldname":"ipsol_response_status","label":"Supplier Response Status","fieldtype":"Select","options":"\nWill Quote\nQuotation Received\nTechnical Clarification\nNo Stock\nNo Quote\nNot Our Product\nInvalid Email\nDiscontinued Product\nDo Not Contact","allow_on_submit":1}
    ]}, update=True)

    create_custom_fields({"Email Queue": [
        {"fieldname":"ipsol_retry_after","label":"RFQ Retry After","fieldtype":"Datetime","read_only":1},
        {"fieldname":"ipsol_temporary_failures","label":"RFQ Temporary Failures","fieldtype":"Int","read_only":1}
    ]}, update=True)

    ensure_costing_doctype()
    ensure_price_intelligence()
    from ipsol_rfq_manager.procurement_schema import ensure_schema as ensure_procurement
    from ipsol_rfq_manager.conversation_schema import ensure_schema as ensure_conversations
    from ipsol_rfq_manager.operations_schema import ensure_schema as ensure_operations
    from ipsol_rfq_manager.intelligence_schema import ensure_schema as ensure_intelligence
    ensure_procurement()
    ensure_conversations()
    ensure_operations()
    ensure_intelligence()
    from ipsol_rfq_manager.conversation_layout import ensure_conversation_layout
    ensure_conversation_layout()
    from ipsol_rfq_manager.workspace import ensure_workspace
    ensure_workspace()

def ensure_costing_doctype():
    import frappe
    if frappe.db.exists("DocType", "IPSOL Confidential Costing"):
        return
    doc = frappe.get_doc({
        "doctype": "DocType", "name": "IPSOL Confidential Costing",
        "module": "IPSOL RFQ Manager", "custom": 1, "autoname": "hash",
        "fields": [
            {"fieldname":"opportunity","label":"Opportunity","fieldtype":"Link","options":"Opportunity","reqd":1},
            {"fieldname":"quotation","label":"Customer Quotation","fieldtype":"Link","options":"Quotation"},
            {"fieldname":"currency","label":"Currency","fieldtype":"Link","options":"Currency","reqd":1},
            {"fieldname":"costing_snapshot","label":"Costing Snapshot","fieldtype":"Long Text","reqd":1,"read_only":1}
        ],
        "permissions":[{"role":"System Manager","read":1,"create":1,"write":1}]
    })
    doc.insert(ignore_permissions=True)


def ensure_price_intelligence():
    import frappe
    if not frappe.db.exists("DocType", "IPSOL Supplier Price Intelligence"):
        frappe.get_doc({
            "doctype":"DocType","name":"IPSOL Supplier Price Intelligence","module":"IPSOL RFQ Manager",
            "custom":1,"issingle":1,
            "fields":[{"fieldname":"instructions","label":"Price History","fieldtype":"HTML"}],
            "permissions":[{"role":"System Manager","read":1,"write":1},{"role":"Purchase Manager","read":1}]
        }).insert(ignore_permissions=True)
    fields = {}
    for dt, name, label, typ in [
        ("Supplier","custom_supplier_rating","Management Rating (0-5)","Float"),
        ("Supplier Quotation","custom_delivery_time","Delivery Time","Data"),
        ("Supplier Quotation","ipsol_technical_compliance","Technical Compliance","Select")
    ]:
        if not frappe.get_meta(dt).has_field(name):
            field={"fieldname":name,"label":label,"fieldtype":typ}
            if typ=="Select": field["options"]="Unreviewed\nCompliant\nRejected"
            fields.setdefault(dt,[]).append(field)
    if fields: create_custom_fields(fields,update=False)
