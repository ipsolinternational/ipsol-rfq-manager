"""Read-only operator health check. No credentials or tokens are exposed."""

import frappe


@frappe.whitelist()
def health(company=None):
    if not ("System Manager" in frappe.get_roles() or "Sales Manager" in frappe.get_roles() or
            "Purchase Manager" in frappe.get_roles()):
        frappe.throw("Manager permission required", frappe.PermissionError)
    filters = {"company": company} if company else {}
    mail = frappe.get_list("Email Account", filters=filters,
        fields=["name", "email_id", "company", "enable_incoming", "enable_outgoing",
                ], limit_page_length=100)
    for account in mail:
        account["last_received_email"] = frappe.db.get_value("Communication",
            {"email_account": account.name, "sent_or_received": "Received"},
            "communication_date", order_by="communication_date desc")
    conf = frappe.get_single("IPSOL Comms Settings")
    return {"accounts": mail, "dispatch_enabled": bool(conf.dispatch_enabled),
        "rfq_hourly_limit": conf.rfq_hourly_limit, "domain_hourly_limit": conf.domain_hourly_limit,
        "reminder_days": [conf.first_reminder_days, conf.second_reminder_days],
        "queue_errors": frappe.db.count("IPSOL Email Delivery", {"state": "Error"})}
