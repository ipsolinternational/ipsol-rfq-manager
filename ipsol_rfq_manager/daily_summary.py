from hashlib import sha256
from html import escape

import frappe
from frappe.utils import cint, today

@frappe.whitelist()
def summary():
    result = {}
    for label, dt, filters in (
        ("open_opportunities","Opportunity",{"status":["not in",["Lost","Closed","Converted"]]}),
        ("draft_supplier_quotations","Supplier Quotation",{"docstatus":0}),
        ("draft_customer_quotations","Quotation",{"docstatus":0}),
        ("expired_supplier_offers", "Supplier Quotation", [["docstatus", "=", 1], ["valid_till", "is", "set"], ["valid_till", "<", today()]]),
        ("due_team_activities", "IPSOL Sales Activity", [["status", "=", "Open"], ["due_date", "is", "set"], ["due_date", "<=", today()]]),
        ("overdue_shipments", "IPSOL Shipment", [["status", "not in", ["Delivered", "Cancelled"]], ["expected_delivery", "is", "set"], ["expected_delivery", "<", today()]]),
    ):
        if not frappe.db.exists("DocType", dt) or not frappe.has_permission(dt,"read"):
            continue
        result[label] = frappe.get_list(dt,filters=filters,fields=["count(name) as total"])[0].total
    return result

def send_daily():
    if not cint(frappe.conf.get("ipsol_daily_procurement_summary")):
        return
    users = frappe.conf.get("ipsol_daily_summary_users") or []
    if not isinstance(users,list):
        frappe.throw("Configure ipsol_daily_summary_users as a list of user IDs.")
    original = frappe.session.user
    try:
        for user in sorted(set(users)):
            if user in ("Administrator","Guest") or not frappe.db.get_value("User",user,"enabled"):
                continue
            frappe.db.savepoint("ipsol_summary_user")
            try:
                # The User lock serializes concurrent/retried scheduler jobs.
                frappe.db.get_value("User", user, "name", for_update=True)
                key = sha256((user + "|" + today()).encode()).hexdigest()
                if frappe.db.exists("IPSOL Daily Summary Log", {"send_key": key}):
                    continue
                frappe.set_user(user)
                data = summary()
                if data:
                    body = "<h3>Daily procurement summary</h3>" + "".join(
                        "<p>%s: %d</p>" % (escape(label.replace("_", " ").title()), value)
                        for label, value in data.items())
                    frappe.sendmail(recipients=[user], subject="IPSOL Procurement Summary - " + today(),
                                    message=body, now=False)
                    frappe.get_doc(dict(doctype="IPSOL Daily Summary Log", send_key=key,
                        recipient=user, summary_date=today(), state="Queued")).insert(ignore_permissions=True)
            except Exception:
                frappe.db.rollback(save_point="ipsol_summary_user")
                frappe.log_error(frappe.get_traceback(), "IPSOL summary for " + user)
            finally:
                frappe.set_user(original)
    finally:
        frappe.set_user(original)
