"""Keep conversation controls in a dedicated tab without changing business fields.

Frappe places a Custom Field with no ``insert_after`` at the start of a form.
The old conversation tab therefore became the first tab and absorbed the normal
Details fields.  Only our three layout controls are relocated by this repair.
"""
import json

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from ipsol_rfq_manager.conversation_policy import CUSTOMER_TYPES, DOCUMENT_TYPES


PANEL_FIELDS = ("ipsol_conversation_tab", "ipsol_conversation_section", "ipsol_conversation")


def panel_fields(doctype, anchor):
    """A tab and its own section prevent inherited native columns from splitting it."""
    label = "Customer Conversation" if doctype in CUSTOMER_TYPES else "Supplier Conversation"
    if doctype == "Request for Quotation":
        label = "Supplier Conversations"
    return [
        {"fieldname": PANEL_FIELDS[0], "label": label, "fieldtype": "Tab Break", "insert_after": anchor},
        {"fieldname": PANEL_FIELDS[1], "fieldtype": "Section Break", "insert_after": PANEL_FIELDS[0]},
        {"fieldname": PANEL_FIELDS[2], "label": "Conversation", "fieldtype": "HTML", "insert_after": PANEL_FIELDS[1]},
    ]


def business_fields(fields):
    return [field for field in fields if field.fieldname not in PANEL_FIELDS]


def details_anchor(fields):
    """Place newly added data controls at the end of the existing Details area."""
    ordinary = business_fields(fields)
    previous = None
    for field in ordinary:
        if field.fieldtype == "Tab Break":
            break
        previous = field.fieldname
    return previous or (ordinary[-1].fieldname if ordinary else None)


def repair_field_order(value):
    """Move only app layout names; retain the site's order for all other fields."""
    order = json.loads(value) if isinstance(value, str) else list(value)
    if not any(name in PANEL_FIELDS for name in order):
        return None
    repaired = [name for name in order if name not in PANEL_FIELDS] + list(PANEL_FIELDS)
    return json.dumps(repaired) if repaired != order else None


def ensure_conversation_layout():
    """Repair installed metadata, including a customized ``field_order`` override.

    Reference, counter, company and price-review fields remain outside the email
    panel.  Existing custom fields that were explicitly anchored to the old
    panel keep their relative position amongst the other business fields.
    """
    for doctype in DOCUMENT_TYPES:
        meta = frappe.get_meta(doctype)
        ordinary = business_fields(meta.fields)
        if not ordinary:
            # These are standard ERPNext documents and normally have many
            # business fields. Never create a leading app tab as a fallback.
            continue

        existing = {field.fieldname: field for field in meta.fields}
        expected = dict(zip(PANEL_FIELDS, ("Tab Break", "Section Break", "HTML")))
        if any(name in existing and existing[name].fieldtype != typ for name, typ in expected.items()):
            # A same-name data field may be a site customization. Preserve it;
            # the frontend's missing-layout notice explains the required repair.
            continue

        custom_fields = frappe.get_all("Custom Field", filters={"dt": doctype},
                                       fields=["name", "fieldname", "insert_after"])
        by_name = {field.fieldname: field for field in custom_fields}
        changes = []
        previous = None
        for field in ordinary:
            custom = by_name.get(field.fieldname)
            if custom and custom.insert_after in PANEL_FIELDS:
                changes.append({"fieldname": field.fieldname, "insert_after": previous})
            previous = field.fieldname

        # Move app controls after all ordinary fields, never before the Details
        # content. An explicit section gives the HTML its own full-width column.
        changes.extend(panel_fields(doctype, ordinary[-1].fieldname))
        create_custom_fields({doctype: changes}, update=True)

        # Customize Form's field_order takes precedence over insert_after. Repair
        # that override as well, preserving every unrelated field's order.
        setters = frappe.get_all("Property Setter", filters={"doc_type": doctype,
            "doctype_or_field": "DocType", "property": "field_order"}, fields=["name", "value"])
        for setter in setters:
            value = repair_field_order(setter.value)
            if value is not None:
                frappe.db.set_value("Property Setter", setter.name, "value", value, update_modified=False)
        frappe.clear_cache(doctype=doctype)
