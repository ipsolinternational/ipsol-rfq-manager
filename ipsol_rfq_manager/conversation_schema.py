"""Idempotent schema for the application-owned conversation interface."""
import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from ipsol_rfq_manager.conversation_policy import CUSTOMER_TYPES, DOCUMENT_TYPES
from ipsol_rfq_manager.conversation_layout import business_fields, details_anchor, panel_fields


def ensure_schema():
    fields = {}
    for dt in DOCUMENT_TYPES:
        fields[dt] = [
            *[{"fieldname": name, "label": label, "fieldtype": "Int", "default": "0", "read_only": 1, "allow_on_submit": 1, "print_hide": 1, "no_copy": 1, "in_list_view": 1} for name, label in (
                ("custom_unread_emails", "Unread Emails"), ("custom_emails_today", "Emails Today"), ("custom_supplier_unread", "Supplier Unread"))],
            {"fieldname": "custom_last_email_received", "label": "Last Email Received", "fieldtype": "Datetime", "read_only": 1, "allow_on_submit": 1, "print_hide": 1, "no_copy": 1},
        ]
    for dt in CUSTOMER_TYPES:
        fields[dt].append({"fieldname": "custom_customer_rfq_number", "label": "Customer RFQ Reference", "fieldtype": "Data", "read_only": 0 if dt in ("Lead", "Opportunity") else 1, "allow_on_submit": 1, "search_index": 1})
    fields["Lead"].append({"fieldname": "ipsol_conversation_company", "label": "Conversation Company", "fieldtype": "Link", "options": "Company", "description": "Choose the company whose mailbox handles this lead."})
    fields["Communication"] = [
        {"fieldname": "custom_customer_read", "label": "Customer Read", "fieldtype": "Check", "default": "0", "read_only": 1},
        {"fieldname": "custom_rfq_read", "label": "Supplier Read", "fieldtype": "Check", "default": "0", "read_only": 1},
        {"fieldname": "custom_deal_opportunity", "label": "Deal Opportunity", "fieldtype": "Link", "options": "Opportunity"},
        {"fieldname": "custom_rfq_supplier", "label": "RFQ Supplier", "fieldtype": "Link", "options": "Supplier"},
        {"fieldname": "ipsol_company", "label": "Conversation Company", "fieldtype": "Link", "options": "Company", "read_only": 1},
    ]
    fields["Email Account"] = [{"fieldname": "ipsol_company", "label": "IPSOL Conversation Company", "fieldtype": "Link", "options": "Company", "description": "Restricts this mailbox to conversations for this company."}]
    fields["Supplier Quotation"].extend([
        {"fieldname": "ipsol_price_entry_required", "label": "Created for Price Entry", "fieldtype": "Check", "read_only": 1, "no_copy": 1, "print_hide": 1},
        {"fieldname": "ipsol_prices_reviewed", "label": "Prices Reviewed", "fieldtype": "Check", "default": "0", "no_copy": 1, "print_hide": 1, "depends_on": "eval:doc.ipsol_price_entry_required", "description": "Confirm prices against the attached supplier offer before submitting."},
    ])
    for dt in DOCUMENT_TYPES:
        meta = frappe.get_meta(dt)
        ordinary = business_fields(meta.fields)
        anchor = details_anchor(meta.fields)
        # Explicit business-field anchors keep freshly provisioned references,
        # counters and price-review controls out of the conversation-only tab.
        for field in fields[dt]:
            if not meta.has_field(field["fieldname"]):
                field["insert_after"] = anchor
                anchor = field["fieldname"]
        panel_anchor = ordinary[-1].fieldname if ordinary else anchor
        # The new chain may be at the end of an otherwise un-tabbed document.
        if ordinary and panel_anchor == details_anchor(meta.fields):
            panel_anchor = anchor
        fields[dt].extend(panel_fields(dt, panel_anchor))
    # Retain an existing site's compatible custom fields without altering their layout.
    missing = {dt: [field for field in rows if not frappe.get_meta(dt).has_field(field["fieldname"])] for dt, rows in fields.items()}
    create_custom_fields({dt: rows for dt, rows in missing.items() if rows}, update=False)
    if not frappe.db.exists("DocType", "IPSOL Conversation Link"):
        frappe.get_doc({"doctype": "DocType", "name": "IPSOL Conversation Link", "module": "IPSOL RFQ Manager", "custom": 1, "autoname": "field:link_key", "track_changes": 1,
            "fields": [
                {"fieldname": "link_key", "label": "Unique Link", "fieldtype": "Data", "reqd": 1, "unique": 1, "read_only": 1},
                {"fieldname": "scope_key", "label": "Scope", "fieldtype": "Data", "reqd": 1, "search_index": 1},
                {"fieldname": "reference_doctype", "label": "Document Type", "fieldtype": "Link", "options": "DocType", "reqd": 1},
                {"fieldname": "reference_name", "label": "Document", "fieldtype": "Dynamic Link", "options": "reference_doctype", "reqd": 1},
                {"fieldname": "supplier", "label": "Supplier", "fieldtype": "Link", "options": "Supplier"},
                {"fieldname": "company", "label": "Company", "fieldtype": "Link", "options": "Company"},
                {"fieldname": "communication", "label": "Communication", "fieldtype": "Link", "options": "Communication", "reqd": 1, "search_index": 1},
                {"fieldname": "state", "label": "State", "fieldtype": "Select", "options": "Included\nExcluded", "default": "Included", "reqd": 1},
                {"fieldname": "reason", "label": "Reason", "fieldtype": "Small Text"},
            ], "permissions": [{"role": "System Manager", "read": 1}]}).insert(ignore_permissions=True)
