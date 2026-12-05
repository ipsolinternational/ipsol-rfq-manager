"""Opt-in one-time removal of schema introduced after commit a6c0f84.

Never delete original 0.2.0 fields, native ERPNext records, FBR data,
customer RFQ references, or pre-existing manual conversation scripts.
Requires a verified Frappe Cloud database/files backup before activation.
"""
import json
from datetime import datetime, timezone

import frappe
from frappe.utils import cint, get_datetime, now_datetime, convert_utc_to_system_timezone

NEW_FIELDS = {
    "Opportunity": ["ipsol_sales_section", "ipsol_next_follow_up", "ipsol_sales_owner", "ipsol_customer_target", "ipsol_offer_stage"],
    "Quotation": ["ipsol_sales_section", "ipsol_next_follow_up", "ipsol_sales_owner", "ipsol_customer_target", "ipsol_offer_stage", "ipsol_revision_of", "ipsol_revision_reason", "ipsol_costing"],
    "Lead": ["ipsol_conversation_company"],
    "Supplier Quotation": ["ipsol_revises", "ipsol_revision", "ipsol_comparison_cost", "ipsol_normalized_incoterm", "ipsol_normalized_place", "ipsol_price_entry_required", "ipsol_prices_reviewed", "ipsol_technical_compliance", "custom_delivery_time"],
    "Supplier Quotation Item": ["ipsol_opportunity_item", "ipsol_technical_compliance", "ipsol_technical_deviation", "ipsol_manufacturer", "ipsol_origin", "ipsol_alternative_for", "ipsol_minimum_qty", "ipsol_delivery_days", "ipsol_volume_per_unit", "ipsol_hs_code", "ipsol_duty_pct"],
    "Request for Quotation Item": ["ipsol_opportunity_item"],
    "Quotation Item": ["ipsol_opportunity_item"],
    "Sales Order Item": ["ipsol_opportunity_item"],
    "Sales Order": ["ipsol_costing", "ipsol_opportunity", "ipsol_intercompany_deal"],
    "Purchase Order": ["ipsol_costing", "ipsol_opportunity", "ipsol_intercompany_deal"],
    "Company": ["ipsol_minimum_margin"],
    "ToDo": ["ipsol_action_key"],
    "Email Account": ["ipsol_company"],
    "Communication": ["ipsol_company"],
    "Supplier": ["custom_supplier_rating"],
}
DOCUMENT_TYPES = (
    "Lead", "Opportunity", "Quotation", "Sales Order", "Delivery Note",
    "Sales Invoice", "Request for Quotation", "Supplier Quotation",
    "Purchase Order", "Purchase Receipt", "Purchase Invoice",
)
for dt in DOCUMENT_TYPES:
    NEW_FIELDS.setdefault(dt, []).extend(
        ["ipsol_conversation_tab", "ipsol_conversation_section", "ipsol_conversation"]
    )
# Those additional document counters were introduced in 0.3.x, not in 0.2.0.
# Existing Opportunity/Quotation/RFQ read/counter fields are intentionally kept.
for dt in ("Lead", "Sales Order", "Delivery Note", "Sales Invoice",
           "Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice"):
    NEW_FIELDS[dt].extend([
        "custom_unread_emails", "custom_emails_today", "custom_supplier_unread",
        "custom_last_email_received",
    ])
# The v0.3.x customer RFQ reference was provisioned only on sales
# documents. Never remove a same-named field from purchase documents.
for dt in ("Lead", "Sales Order", "Delivery Note", "Sales Invoice"):
    NEW_FIELDS[dt].append("custom_customer_rfq_number")
POST_TARGET_DOCTYPES = (
    "IPSOL Conversation Link", "IPSOL Supplier Price Intelligence",
    "IPSOL Supplier Intelligence", "IPSOL Management Dashboard",
    "IPSOL Sales Activity", "IPSOL Shipment",
    "IPSOL Shipment Document", "IPSOL Shipment Item",
    "IPSOL Intercompany Deal", "IPSOL Daily Summary Log",
    "IPSOL Supplier Certificate", "IPSOL Supplier Capability",
    "IPSOL Actual Cost", "IPSOL Confidential Costing",
)
# Confirmed to exist at a6c0f84: never remove these app fields or its DocType.
LEGACY_FIELDS = {
    "Supplier": {"ipsol_classification_section", "ipsol_verification", "ipsol_product_notes"}
                | {"ipsol_secondary_group_" + str(n) for n in range(1, 10)},
    "Request for Quotation Supplier": {"ipsol_dispatch_state", "ipsol_communication", "ipsol_response_status"},
    "Email Queue": {"ipsol_retry_after", "ipsol_temporary_failures"},
}
COMPLETE_KEY = "ipsol_cleanup_a6c0f84_all_doctypes_complete"
TARGET_COMMIT_UTC = datetime(2026, 12, 4, 4, 42, 18, tzinfo=timezone.utc)
# These generic names may also have been created independently by older site
# Client Scripts. Only remove one if its Custom Field record was created after
# the target commit; never infer origin from the name alone.
SHARED_FIELD_NAMES = {
    "custom_unread_emails", "custom_emails_today", "custom_supplier_unread",
    "custom_last_email_received", "custom_customer_rfq_number",
    "custom_delivery_time", "custom_supplier_rating",
}


def _date_after_target(row):
    """Frappe stores Custom Field.creation in the site's system timezone."""
    if not row.creation:
        return False
    cutoff = convert_utc_to_system_timezone(TARGET_COMMIT_UTC).replace(tzinfo=None)
    created = get_datetime(row.creation)
    if created.tzinfo is not None:
        created = created.replace(tzinfo=None)
    return created > cutoff


def _field_inventory():
    output, older = {}, {}
    for dt, names in NEW_FIELDS.items():
        allowed = sorted(set(names) - LEGACY_FIELDS.get(dt, set()))
        rows = frappe.get_all(
            "Custom Field", filters={"dt": dt, "fieldname": ["in", allowed]},
            fields=["name", "fieldname", "insert_after", "creation"],
            limit_page_length=0,
        )
        eligible = [r for r in rows if r.fieldname not in SHARED_FIELD_NAMES or _date_after_target(r)]
        old = [r for r in rows if r.fieldname in SHARED_FIELD_NAMES and not _date_after_target(r)]
        if eligible:
            output[dt] = eligible
        if old:
            older[dt] = old
    return output, older


def _unclassified_ipsol_fields():
    """Extra names are review-only; never delete unknown fields automatically."""
    planned = {(dt, name) for dt, names in NEW_FIELDS.items() for name in names}
    original = {(dt, name) for dt, names in LEGACY_FIELDS.items() for name in names}
    rows = frappe.get_all(
        "Custom Field", filters={"fieldname": ["like", "ipsol_%"]},
        fields=["dt", "fieldname", "creation"], limit_page_length=0,
    )
    return [
        {"doctype": row.dt, "fieldname": row.fieldname, "created": str(row.creation)}
        for row in rows if row.fieldname.startswith("ipsol_")
        and (row.dt, row.fieldname) not in planned | original
        and _date_after_target(row)
    ]


def _other_recent_custom_fields():
    """Report every other newer Custom Field, regardless of name or DocType.

    Creation date alone does not establish this app as the owner, so this list
    is review-only. It may include unrelated FBR or manually created fields.
    """
    known = {(dt, field) for dt, names in NEW_FIELDS.items() for field in names}
    known.update((dt, field) for dt, names in LEGACY_FIELDS.items() for field in names)
    rows = frappe.get_all("Custom Field", fields=["dt", "fieldname", "creation"],
                          limit_page_length=0)
    return [
        {"doctype": row.dt, "fieldname": row.fieldname, "created": str(row.creation)}
        for row in rows
        if (row.dt, row.fieldname) not in known and _date_after_target(row)
    ]


def _custom_fields():
    return _field_inventory()[0]


def inventory():
    """Read-only preview of fields, owned DocTypes, and record counts."""
    doctypes = []
    for dt in POST_TARGET_DOCTYPES:
        info = frappe.db.get_value("DocType", dt, ["custom", "module"], as_dict=True)
        if info and cint(info.custom) and info.module == "IPSOL RFQ Manager":
            single = bool(cint(frappe.get_meta(dt).issingle))
            records = None if single else (frappe.db.count(dt) if frappe.db.table_exists(dt) else "table missing")
            doctypes.append({"name": dt, "records": records})
    workspace = frappe.db.get_value("Workspace", "IPSOL Trading", "module")
    deletable, older = _field_inventory()
    return {
        "fields": {dt: [r.fieldname for r in rows] for dt, rows in deletable.items()},
        "skipped_pre_target_shared_fields": {dt: [r.fieldname for r in rows] for dt, rows in older.items()},
        "unclassified_ipsol_fields_manual_review_only": _unclassified_ipsol_fields(),
        "other_recent_custom_fields_manual_review_only": _other_recent_custom_fields(),
        "cleanup_version": "all-doctypes-a6c0f84-v2",
        "doctypes": doctypes,
        "workspace": "IPSOL Trading" if workspace == "IPSOL RFQ Manager" else None,
        "roles": [role for role in ("IPSOL Costing User", "IPSOL Costing Manager") if frappe.db.exists("Role", role)],
        "retained": ["IPSOL Email Reservation", "Supplier classification", "RFQ dispatch", "old supplier conversation HTML", "original customer RFQ number", "old Communication email read/link fields", "FBR invoicing"],
    }


@frappe.whitelist()
def preview():
    if "System Manager" not in frappe.get_roles(frappe.session.user):
        frappe.throw("System Manager role required", frappe.PermissionError)
    return inventory()


def _fix_layout_anchors(dt, removed):
    # Custom Fields added AFTER an app tab must no longer point to a removed tab.
    previous = None
    preceding = {}
    for field in frappe.get_meta(dt).fields:
        if field.fieldname in removed:
            preceding[field.fieldname] = previous
        elif field.fieldname:
            previous = field.fieldname
    rows = frappe.get_all("Custom Field", filters={"dt": dt},
                          fields=["name", "fieldname", "insert_after"], limit_page_length=0)
    for row in rows:
        if row.fieldname not in removed and row.insert_after in removed:
            frappe.db.set_value("Custom Field", row.name, "insert_after",
                                preceding.get(row.insert_after), update_modified=False)
    setters = frappe.get_all("Property Setter", filters={"doc_type": dt, "property": "field_order"},
                             fields=["name", "value"], limit_page_length=0)
    for setter in setters:
        try:
            order = json.loads(setter.value)
        except (TypeError, ValueError):
            continue
        if isinstance(order, list) and any(name in removed for name in order):
            frappe.db.set_value("Property Setter", setter.name, "value",
                                json.dumps([name for name in order if name not in removed]),
                                update_modified=False)


def maybe_cleanup():
    """Run only after explicit site owner backup confirmation and site update."""
    if not cint(frappe.conf.get("ipsol_cleanup_after_a6c0f84") or 0):
        return
    if frappe.db.get_default(COMPLETE_KEY):
        return
    if not cint(frappe.conf.get("ipsol_cleanup_backup_confirmed") or 0):
        frappe.throw("A verified database/files backup is required before deleting 0.3.x metadata.")
    before = inventory()
    frappe.logger("ipsol_rollback").warning("Beginning requested cleanup %s", frappe.as_json(before))
    if before["workspace"]:
        frappe.delete_doc("Workspace", "IPSOL Trading", ignore_permissions=True, force=True)
    for dt, rows in _custom_fields().items():
        removed = {row.fieldname for row in rows}
        _fix_layout_anchors(dt, removed)
        for row in rows:
            frappe.delete_doc("Custom Field", row.name, ignore_permissions=True, force=True)
        frappe.clear_cache(doctype=dt)
    # Delete only custom DocTypes owned by this app, never user/customer/vendor data.
    for dt in POST_TARGET_DOCTYPES:
        info = frappe.db.get_value("DocType", dt, ["custom", "module"], as_dict=True)
        if not info:
            continue
        if not cint(info.custom) or info.module != "IPSOL RFQ Manager":
            frappe.throw("Refusing to remove an unowned DocType: " + dt)
        frappe.delete_doc("DocType", dt, ignore_permissions=True, force=True)
    # A role assigned to a user is not removed, to avoid modifying permissions.
    for role in ("IPSOL Costing User", "IPSOL Costing Manager"):
        if frappe.db.exists("Role", role) and not frappe.db.exists("Has Role", {"role": role}):
            frappe.delete_doc("Role", role, ignore_permissions=True, force=True)
    frappe.db.set_default(COMPLETE_KEY, str(now_datetime()))
    frappe.logger("ipsol_rollback").warning("Finished requested a6c0f84 metadata cleanup")
