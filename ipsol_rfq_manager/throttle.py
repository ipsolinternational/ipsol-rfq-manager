import frappe
from frappe.utils import add_to_date, now_datetime
from frappe.email.doctype.email_queue.email_queue import EmailQueue

LOG = "IPSOL Email Reservation"

class ManagedEmailQueue(EmailQueue):
    def send(self, *args, **kwargs):
        # Site-wide conservative quota, counting each recipient and retry.
        # Fail closed until staging validation and explicit activation.
        if not frappe.conf.get("ipsol_rfq_dispatch_enabled"):
            if self.reference_doctype == "Request for Quotation":
                return
            return super().send(*args, **kwargs)
        if not self.can_send_now():
            return
        with frappe.cache.lock("ipsol_email_quota", timeout=900, blocking_timeout=1):
            self.reload()
            if not self.can_send_now():
                return
            count = sum(not r.is_mail_sent() for r in self.recipients)
            if not count:
                return
            is_rfq = self.reference_doctype == "Request for Quotation"
            if is_rfq and not frappe.db.exists("Request for Quotation", {
                "name": self.reference_name, "docstatus": 1
            }):
                return
            cutoff = add_to_date(now_datetime(), hours=-1)
            total, rfq = frappe.db.sql("""
                SELECT COALESCE(SUM(recipient_count),0),
                       COALESCE(SUM(CASE WHEN is_rfq=1 THEN recipient_count ELSE 0 END),0)
                FROM `tabIPSOL Email Reservation` WHERE creation >= %s
            """, (cutoff,))[0]
            domain_limit = min(180, max(1, int(frappe.conf.get("ipsol_domain_hourly_limit", 180))))
            rfq_limit = min(domain_limit, 120, max(1, int(frappe.conf.get("ipsol_rfq_hourly_limit", 120))))
            if total + count > domain_limit or (is_rfq and rfq + count > rfq_limit):
                return
            if is_rfq and frappe.db.exists(LOG, {
                "is_rfq": 1, "creation": [">=", add_to_date(now_datetime(), seconds=-30)]
            }):
                return
            frappe.get_doc({"doctype": LOG, "recipient_count": count, "is_rfq": int(is_rfq),
                            "queue_name": self.name}).insert(ignore_permissions=True)
            frappe.db.commit()
            return super().send(*args, **kwargs)
