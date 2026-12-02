import re
import frappe
from frappe import _
from frappe.core.doctype.communication.email import make
from frappe.utils import validate_email_address
from erpnext.buying.doctype.request_for_quotation.request_for_quotation import RequestforQuotation

from ipsol_rfq_manager.routing import require_sender

CHILD = "Request for Quotation Supplier"

class ManagedRFQ(RequestforQuotation):
    def check_template(self):
        template = self.mfs_html if self.use_html else self.message_for_supplier
        if not template or re.search(r"\b(portal_link|update_password_link)\b", template, re.I):
            frappe.throw(_("Use a nonempty RFQ email template without portal or password links."))

    def on_submit(self):
        self.check_template()
        self.db_set("status", "Submitted")
        for row in self.suppliers:
            row.db_set("quote_status", "Pending")
        self.send_to_supplier()

    def send_to_supplier(self):
        self.check_template()
        if any(row.send_email for row in self.suppliers):
            require_sender(self.company)
        for row in self.suppliers:
            if row.send_email and not row.email_sent and not row.ipsol_dispatch_state:
                if not row.email_id:
                    frappe.throw(_("Missing email for {0}").format(row.supplier))
                validate_email_address(row.email_id, throw=True)
                row.db_set("ipsol_dispatch_state", "Pending")

    @frappe.whitelist()
    def get_supplier_email_preview(self, supplier):
        self.check_template()
        row = next((r for r in self.suppliers if r.supplier == supplier), None)
        if not row:
            frappe.throw(_("Supplier not in RFQ"))
        self.update_supplier_part_no(supplier)
        return self.supplier_rfq_mail(row, "", "", preview=True)

    def send_email(self, data, sender, subject, message, attachments):
        sender = require_sender(self.company)
        result = make(doctype=self.doctype, name=self.name, recipients=data.email_id,
                      sender=sender, subject=subject, content=message,
                      attachments=attachments, send_email=True, now=False)
        data.db_set("ipsol_communication", result["name"])
        data.db_set("ipsol_dispatch_state", "Queued")

@frappe.whitelist(methods=["POST"])
def schedule_existing(rfq_name):
    doc = frappe.get_doc("Request for Quotation", rfq_name)
    doc.check_permission("write")
    doc.check_permission("email")
    if doc.docstatus == 1:
        doc.send_to_supplier()

def dispatch():
    if not int(frappe.conf.get("ipsol_rfq_dispatch_enabled") or 0):
        return
    with frappe.cache.lock("ipsol_rfq_dispatch", timeout=900, blocking_timeout=1):
        rows = frappe.db.sql("""
            SELECT s.name, s.parent FROM `tabRequest for Quotation Supplier` s
            JOIN `tabRequest for Quotation` r ON r.name=s.parent
            WHERE r.docstatus=1 AND s.ipsol_dispatch_state='Pending'
            ORDER BY r.creation, s.idx LIMIT 20
        """, as_dict=True)
        for entry in rows:
            try:
                doc = frappe.get_doc("Request for Quotation", entry.parent)
                row = next(r for r in doc.suppliers if r.name == entry.name)
                if doc.docstatus != 1 or row.ipsol_dispatch_state != "Pending":
                    continue
                if not row.send_email or frappe.db.get_value("Supplier", row.supplier, "disabled"):
                    raise ValueError("Supplier disabled or sending unchecked")
                doc.check_template()
                doc.update_supplier_part_no(row.supplier)
                doc.supplier_rfq_mail(row, "", "")
                frappe.db.commit()
            except Exception:
                frappe.db.rollback()
                frappe.db.set_value(CHILD, entry.name, "ipsol_dispatch_state", "Failed")
                frappe.log_error(title="RFQ preparation failed")
                frappe.db.commit()
        queued = frappe.get_all(CHILD, filters={"ipsol_dispatch_state": "Queued", "email_sent": 0},
                                fields=["name", "ipsol_communication"], limit_page_length=500)
        for row in queued:
            if row.ipsol_communication and frappe.db.exists("Email Queue", {
                "communication": row.ipsol_communication, "status": "Sent"
            }):
                frappe.db.set_value(CHILD, row.name, "email_sent", 1)
        frappe.db.commit()
