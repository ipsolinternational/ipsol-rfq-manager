import frappe
from frappe.utils import add_to_date, now_datetime

@frappe.whitelist()
def quota():
    if not set(frappe.get_roles()) & {"System Manager", "Purchase Manager"}:
        frappe.throw("Not permitted", frappe.PermissionError)
    cutoff = add_to_date(now_datetime(), hours=-1)
    domain_limit = min(180, max(1, int(frappe.conf.get("ipsol_domain_hourly_limit", 180))))
    rfq_limit = min(domain_limit, 120, max(1, int(frappe.conf.get("ipsol_rfq_hourly_limit", 120))))
    result = []
    for domain in ("ipsol-intl.com", "ngt-fzco.ae"):
        total, rfq = frappe.db.sql("""
            SELECT COALESCE(SUM(recipient_count),0),
            COALESCE(SUM(CASE WHEN is_rfq=1 THEN recipient_count ELSE 0 END),0)
            FROM `tabIPSOL Email Reservation`
            WHERE creation >= %s AND (sender_domain=%s OR sender_domain IS NULL OR sender_domain='')
        """, (cutoff, domain))[0]
        result.append(dict(domain=domain,total=int(total),rfq=int(rfq),
            domain_limit=domain_limit,rfq_limit=rfq_limit,
            available=max(0,min(domain_limit-int(total),rfq_limit-int(rfq)))))
    return result
