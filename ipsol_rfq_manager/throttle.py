import smtplib
from ipsol_rfq_manager.rejections import blocked, record
import frappe
from frappe.utils import add_to_date, now_datetime
from frappe.email.doctype.email_queue.email_queue import EmailQueue

from ipsol_rfq_manager.routing import address, expected_sender

LOG = "IPSOL Email Reservation"

class ManagedEmailQueue(EmailQueue):
    def send(self, *args, **kwargs):
        # Site-wide conservative quota, counting each recipient and retry.
        # Fail closed until staging validation and explicit activation.
        if not int(frappe.conf.get("ipsol_rfq_dispatch_enabled") or 0):
            if self.reference_doctype == "Request for Quotation":
                return
            return super().send(*args, **kwargs)
        if not self.can_send_now():
            return
        with frappe.cache.lock("ipsol_email_quota", timeout=900, blocking_timeout=1):
            self.reload()
            if not self.can_send_now():
                return
            if self.reference_doctype == "Request for Quotation" and self.ipsol_retry_after:
                from frappe.utils import get_datetime
                if get_datetime(self.ipsol_retry_after) > now_datetime():
                    return
            pending = [r for r in self.recipients if not r.is_mail_sent()]
            if self.reference_doctype == "Request for Quotation" and any(blocked(address(r.recipient)) for r in pending):
                self.db_set("status", "Error")
                frappe.db.commit()
                return
            count = len(pending)
            if not count:
                return
            is_rfq = self.reference_doctype == "Request for Quotation"
            if is_rfq and not frappe.db.exists("Request for Quotation", {
                "name": self.reference_name, "docstatus": 1
            }):
                return
            account = self.get_email_account(raise_error=True)
            actual = address(account.email_id)
            domain = actual.rpartition("@")[2]
            if not domain:
                return
            if is_rfq:
                company = frappe.db.get_value("Request for Quotation", self.reference_name, "company")
                if actual != expected_sender(company) or address(self.sender) != actual:
                    return
            cutoff = add_to_date(now_datetime(), hours=-1)
            total, rfq = frappe.db.sql("""
                SELECT COALESCE(SUM(recipient_count),0),
                       COALESCE(SUM(CASE WHEN is_rfq=1 THEN recipient_count ELSE 0 END),0)
                FROM `tabIPSOL Email Reservation` WHERE creation >= %s AND (sender_domain = %s OR sender_domain IS NULL OR sender_domain = '')
            """, (cutoff, domain))[0]
            domain_limit = min(180, max(1, int(frappe.conf.get("ipsol_domain_hourly_limit", 180))))
            rfq_limit = min(domain_limit, 120, max(1, int(frappe.conf.get("ipsol_rfq_hourly_limit", 120))))
            if total + count > domain_limit or (is_rfq and rfq + count > rfq_limit):
                return
            # Permit scheduler batches within the rolling per-domain quotas.
            # A per-message cooldown here would defer the rest of each flush.
            frappe.get_doc({"doctype": LOG, "recipient_count": count, "is_rfq": int(is_rfq),
                            "sender_domain": domain, "queue_name": self.name}).insert(ignore_permissions=True)
            frappe.db.commit()
            try:
                return super().send(*args, **kwargs)
            except smtplib.SMTPRecipientsRefused as exc:
                if is_rfq:
                    permanent = [record(address(email), code, message)
                                 for email, (code, message) in exc.recipients.items()]
                    if permanent and all(permanent):
                        self.db_set("status", "Error")
                        frappe.db.commit()
                        return
                    codes = [int(code) for code, message in exc.recipients.values()]
                    if codes and all(400 <= code < 500 for code in codes):
                        failures = int(self.ipsol_temporary_failures or 0) + 1
                        values = {"ipsol_temporary_failures": failures}
                        if failures <= 3:
                            values.update(status="Not Sent", ipsol_retry_after=add_to_date(now_datetime(), minutes=(15,30,60)[failures-1]))
                        else:
                            values.update(status="Error", ipsol_retry_after=None)
                        frappe.db.set_value(self.doctype, self.name, values)
                        frappe.db.commit()
                        return
                    frappe.db.commit()
                raise
