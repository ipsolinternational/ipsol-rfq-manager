import frappe
from frappe.utils import today

@frappe.whitelist()
def summary():
    result = {}
    for label, dt, filters in (
        ("open_opportunities","Opportunity",{"status":["not in",["Lost","Closed","Converted"]]}),
        ("draft_supplier_quotations","Supplier Quotation",{"docstatus":0}),
        ("draft_customer_quotations","Quotation",{"docstatus":0}),
        ("expired_supplier_offers","Supplier Quotation",{"docstatus":1,"valid_till":["<",today()]}),
    ):
        if not frappe.has_permission(dt,"read"):
            continue
        result[label] = frappe.get_list(dt,filters=filters,fields=["count(name) as total"])[0].total
    return result

def send_daily():
    if not frappe.conf.get("ipsol_daily_procurement_summary"):
        return
    users = frappe.conf.get("ipsol_daily_summary_users") or []
    if not isinstance(users,list):
        frappe.throw("Configure ipsol_daily_summary_users as a list of user IDs.")
    original = frappe.session.user
    try:
        for user in set(users):
            if user in ("Administrator","Guest") or not frappe.db.get_value("User",user,"enabled"):
                continue
            frappe.set_user(user)
            data = summary()
            if data:
                body = "<h3>Daily procurement summary</h3>" + "".join("<p>%s: %d</p>" % (key.replace("_"," ").title(),value) for key,value in data.items())
                frappe.sendmail(recipients=[user],subject="IPSOL Procurement Summary - "+today(),message=body)
    finally:
        frappe.set_user(original)
