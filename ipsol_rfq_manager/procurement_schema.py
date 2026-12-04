"""Idempotent metadata migration for procurement and private costing."""
import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def field(name, label, typ, **kwargs):
    return dict(fieldname=name, label=label, fieldtype=typ, **kwargs)


def ensure_schema():
    for role in ("IPSOL Costing User", "IPSOL Costing Manager"):
        if not frappe.db.exists("Role", role):
            frappe.get_doc(dict(doctype="Role", role_name=role, desk_access=1)).insert(ignore_permissions=True)
    custom = {}
    for dt in ("Request for Quotation Item", "Supplier Quotation Item", "Quotation Item"):
        custom[dt] = [field("ipsol_opportunity_item", "Opportunity Line ID", "Data", print_hide=1,
                            allow_on_submit=1 if dt == "Request for Quotation Item" else 0,
                            description="Exact Opportunity item row. Repeated item codes must be mapped separately.")]
    custom["Supplier Quotation Item"] += [
        field("ipsol_technical_compliance", "Technical Review", "Select", options="Unreviewed\nCompliant\nDeviation\nRejected", default="Unreviewed"),
        field("ipsol_technical_deviation", "Technical Deviation", "Small Text"),
        field("ipsol_manufacturer", "Offered Manufacturer", "Data"),
        field("ipsol_origin", "Country of Origin", "Link", options="Country"),
        field("ipsol_alternative_for", "Alternative for Item", "Link", options="Item"),
        field("ipsol_minimum_qty", "Minimum Order Quantity", "Float", non_negative=1),
        field("ipsol_delivery_days", "Delivery (Days)", "Int", non_negative=1),
        field("ipsol_volume_per_unit", "Volume per Selling Unit (m³)", "Float", non_negative=1),
        field("ipsol_hs_code", "HS Code", "Data"),
        field("ipsol_duty_pct", "Estimated Duty (%)", "Percent", non_negative=1,
              description="User-verified estimate; this app does not determine statutory rates.")]
    custom["Supplier Quotation"] = [
        field("ipsol_revises", "Revision of Supplier Quotation", "Link", options="Supplier Quotation", read_only=1),
        field("ipsol_revision", "Offer Revision", "Int", read_only=1),
        field("ipsol_comparison_cost", "Additional Estimated Landed Costs", "Currency", options="currency", non_negative=1,
              description="Total in this offer currency, allocated by purchase value for comparison. Excludes recoverable taxes."),
        field("ipsol_normalized_incoterm", "Costed Incoterm", "Link", options="Incoterm",
              description="Use only after entering the costs required to reach this Incoterm."),
        field("ipsol_normalized_place", "Costed Destination", "Data")]
    custom["Company"] = [field("ipsol_minimum_margin", "Minimum Quotation Margin (%)", "Percent", default="0", non_negative=1,
                               description="Private-costing offers below this margin require an IPSOL Costing Manager approval.")]
    for dt in ("Quotation", "Sales Order", "Purchase Order"):
        custom.setdefault(dt, []).append(field("ipsol_costing", "Confidential Costing Reference", "Link", options="IPSOL Confidential Costing",
                                               read_only=1, print_hide=1, report_hide=1, hidden=1, no_copy=1))
        if dt != "Quotation":
            custom[dt].append(field("ipsol_opportunity", "Opportunity", "Link", options="Opportunity", read_only=1, print_hide=1))
    # Source row references contain no amounts. Prices/profits remain solely in the permission-protected costing.
    custom["Sales Order Item"] = [field("ipsol_opportunity_item", "Opportunity Line ID", "Data", read_only=1, print_hide=1)]
    create_custom_fields(custom, update=True)
    _ensure_costing()
    _upsert_doctype("IPSOL Actual Cost", [
        field("costing", "Confidential Costing", "Link", options="IPSOL Confidential Costing", reqd=1),
        field("company", "Company", "Link", options="Company", reqd=1),
        field("posting_date", "Posting Date", "Date", default="Today", reqd=1),
        field("category", "Category", "Select", options="Purchase\nFreight\nInsurance\nDuty\nNonrecoverable Tax\nRecoverable Tax\nClearing\nPort\nTransport\nBanking\nCommission\nPenalty\nOther", reqd=1),
        field("currency", "Currency", "Link", options="Currency", reqd=1),
        field("amount", "Amount", "Currency", options="currency", reqd=1, non_negative=1),
        field("conversion_rate", "Rate to Costing Currency", "Float", reqd=1, default="1"),
        field("base_conversion_rate", "Rate to Company Currency", "Float", read_only=1,
              description="Historical rate on the actual cost posting date; 1 for company currency."),
        field("recoverable", "Recoverable Tax (Exclude from Profit Cost)", "Check"),
        field("reference_doctype", "Evidence Type", "Link", options="DocType"),
        field("reference_name", "Evidence Document", "Dynamic Link", options="reference_doctype"),
        field("evidence", "Cost Evidence", "Attach"),
        field("notes", "Notes", "Small Text")], _private_permissions())


def _private_permissions():
    return [dict(role=role, read=1, create=1, write=1, report=1, export=1)
            for role in ("System Manager", "IPSOL Costing Manager", "IPSOL Costing User")]


def _ensure_costing():
    _upsert_doctype("IPSOL Confidential Costing", [
        field("opportunity", "Opportunity", "Link", options="Opportunity", reqd=1, read_only=1),
        field("company", "Company", "Link", options="Company", reqd=1, read_only=1),
        field("quotation", "Customer Quotation", "Link", options="Quotation", read_only=1),
        field("currency", "Currency", "Link", options="Currency", reqd=1, read_only=1),
        field("revision_of", "Previous Costing Revision", "Link", options="IPSOL Confidential Costing", read_only=1),
        field("revision", "Revision", "Int", read_only=1),
        field("approval_status", "Minimum Margin Approval", "Select", options="Not Required\nPending\nApproved\nRejected", read_only=1, default="Not Required"),
        field("approved_by", "Approved By", "Link", options="User", read_only=1),
        field("approved_at", "Approved At", "Datetime", read_only=1),
        field("approval_reason", "Approval / Rejection Reason", "Small Text", read_only=1),
        field("quotation_fingerprint", "Approved Quotation Fingerprint", "Data", read_only=1, hidden=1),
        field("request_key", "Creation Request Key", "Data", read_only=1, hidden=1, unique=1),
        field("snapshot_digest", "Snapshot Integrity", "Data", read_only=1, hidden=1),
        field("legacy_unverified", "Legacy Costing — Re-cost Before Ordering", "Check", read_only=1),
        field("actual_costs_complete", "Actual Costs Reviewed as Complete", "Check", read_only=1),
        field("actual_reviewed_by", "Actual Costs Reviewed By", "Link", options="User", read_only=1),
        field("actual_reviewed_at", "Actual Costs Reviewed At", "Datetime", read_only=1),
        field("actual_review_note", "Actual Cost Completion Note", "Small Text", read_only=1),
        field("costing_snapshot", "Immutable Costing Snapshot", "Long Text", reqd=1, read_only=1),
        field("costing_preview", "Costing Review", "HTML")], _private_permissions())
    for row in frappe.get_all("IPSOL Confidential Costing", fields=["name", "quotation", "opportunity", "company", "snapshot_digest"], limit_page_length=0):
        if row.snapshot_digest:
            continue
        company = row.company or (frappe.db.get_value("Quotation", row.quotation, "company") if row.quotation else None)
        company = company or (frappe.db.get_value("Opportunity", row.opportunity, "company") if row.opportunity else None)
        frappe.db.set_value("IPSOL Confidential Costing", row.name, {"company": company, "legacy_unverified": 1}, update_modified=False)


def _upsert_doctype(name, fields, permissions):
    if frappe.db.exists("DocType", name):
        doc = frappe.get_doc("DocType", name)
        if not doc.custom:
            frappe.throw(f"{name} already exists as a standard DocType; migrate it explicitly before upgrading.")
        found = {row.fieldname: row for row in doc.fields}
        for value in fields:
            if value["fieldname"] in found:
                found[value["fieldname"]].update(value)
            else:
                # Old costing records do not yet have company/revision. Avoid a required-column backfill failure.
                doc.append("fields", value)
        doc.set("permissions", permissions)
        doc.track_changes = 1
        doc.save(ignore_permissions=True)
    else:
        frappe.get_doc(dict(doctype="DocType", name=name, module="IPSOL RFQ Manager", custom=1,
                            autoname="hash", track_changes=1, fields=fields, permissions=permissions)).insert(ignore_permissions=True)
