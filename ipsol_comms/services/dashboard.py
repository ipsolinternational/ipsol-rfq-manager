"""Lightweight Opportunity and RFQ dashboards + native Frappe assignments."""

import frappe
from frappe.utils import nowdate, add_days, get_datetime

from ipsol_comms.services.common import safe_scope
from ipsol_comms.services.personal_list import apply_counts


@frappe.whitelist()
def overview(doctype, company=None):
    if doctype not in ("Opportunity", "Request for Quotation"):
        frappe.throw("Unsupported dashboard")
    user = frappe.session.user
    if company and not frappe.has_permission("Company", doc=company, ptype="read"):
        frappe.throw("Not permitted to read company", frappe.PermissionError)
    filters = {"company": company} if company else {}
    today = nowdate()
    if doctype == "Opportunity":
        rows = frappe.get_list("Opportunity", filters=filters,
            fields=["name", "company", "status", "party_name", "opportunity_owner",
                    "custom_customer_rfq_number", "custom_customer_quotation_deadline",
                    "custom_unread_emails", "custom_emails_today"],
            order_by="custom_customer_quotation_deadline asc", limit_page_length=500)
        apply_counts(doctype, rows)
        active = [r for r in rows if r.status not in ("Closed", "Lost", "Converted")]
        for row in active:
            row["due_date"] = str(row.custom_customer_quotation_deadline or "")[:10]
        due = [r for r in active if r.due_date == today]
        overdue = [r for r in active if r.due_date and r.due_date < today]
        return {"doctype": doctype, "counts": {
            "active": len(active), "due_today": len(due), "overdue": len(overdue),
            "unread": sum(int(r.custom_unread_emails or 0) for r in active),
            "received_today": sum(int(r.custom_emails_today or 0) for r in active)},
            "rows": list({r.name:r for r in (overdue + due + active)}.values())[:100]}

    rfqs = frappe.get_list("Request for Quotation", filters=filters,
        fields=["name", "company", "status", "docstatus", "opportunity",
                "custom_ipsol_cst_due", "custom_ipsol_cst_status", "custom_unread_emails",
                "custom_emails_today"], order_by="custom_ipsol_cst_due asc", limit_page_length=500)
    apply_counts(doctype, rfqs)
    active = [r for r in rfqs if r.docstatus != 2]
    due = [r for r in active if str(r.custom_ipsol_cst_due or "") == today and r.custom_ipsol_cst_status not in ("Approved",)]
    overdue = [r for r in active if r.custom_ipsol_cst_due and str(r.custom_ipsol_cst_due) < today and
               r.custom_ipsol_cst_status not in ("Approved",)]
    return {"doctype": doctype, "counts": {
        "active": len(active), "cst_due_today": len(due), "cst_overdue": len(overdue),
        "unread": sum(int(r.custom_unread_emails or 0) for r in active),
        "supplier_emails_today": sum(int(r.custom_emails_today or 0) for r in active)},
        "rows": list({r.name:r for r in (overdue + due + active)}.values())[:100]}


@frappe.whitelist(methods=["POST"])
def assign_work(doctype, name, user, due_date, message, priority="High", work_type="Follow Up"):
    doc = safe_scope(doctype, name, "write")
    if not frappe.db.exists("User", {"name": user, "enabled": 1}):
        frappe.throw("Choose an enabled system user")
    if work_type not in ("Follow Up", "Prepare Comparison Sheet", "Customer Quotation", "Technical Clarification"):
        frappe.throw("Invalid assignment category")
    if doctype == "Opportunity" and work_type == "Prepare Comparison Sheet":
        frappe.throw("Assign comparison-sheet work from the RFQ")
    if priority not in ("Low", "Medium", "High"):
        frappe.throw("Invalid priority")
    if len(message or "") > 2000:
        frappe.throw("Instruction too long")
    # Built-in Assignment and ToDo system. No custom task/notification DocTypes.
    from frappe.desk.form.assign_to import add
    result = add({"doctype": doctype, "name": name, "assign_to": frappe.as_json([user]),
                  "date": due_date, "priority": priority,
                  "description": f"{work_type}: {message or ''}"})
    if doctype == "Request for Quotation" and work_type == "Prepare Comparison Sheet":
        frappe.db.set_value(doctype, name, {"custom_ipsol_cst_due": due_date,
            "custom_ipsol_cst_status": "Assigned"})
    return {"assigned_to": user, "result": result}


@frappe.whitelist(methods=["POST"])
def set_cst_status(rfq, status):
    doc = safe_scope("Request for Quotation", rfq, "write")
    allowed = ("Not Started", "Assigned", "In Progress", "Ready for Review", "Approved")
    if status not in allowed:
        frappe.throw("Invalid comparison sheet status")
    frappe.db.set_value("Request for Quotation", rfq, "custom_ipsol_cst_status", status)
    doc.add_comment("Comment", "Comparison sheet status: " + status)
    return {"status": status}
