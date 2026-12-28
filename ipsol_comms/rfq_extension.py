"""Minimal RFQ extension: ERPNext's portal sending must never run for this app.

Frappe v16 extend_doctype_class composes this mixin with ERPNext's base RFQ class.
The override intercepts *every* native call of send_to_supplier (including the
standard post-submit action). No Website Users or portal contacts are created.
"""

import frappe
from frappe.model.document import Document


class EmailOnlyRFQMixin(Document):
    def send_to_supplier(self):
        """Schedule our email-only dispatcher; do NOT call super().send_to_supplier()."""
        if self.docstatus != 1:
            return
        if not any(row.get("send_email") and row.get("email_id") for row in self.get("suppliers") or []):
            return
        # Ensure a valid sending account exists before scheduling. Only a staff-authored
        # and explicitly submitted RFQ can initiate the send.
        from ipsol_comms.services.dispatch import queue_rfq
        queue_rfq(self.name)

    @frappe.whitelist()
    def get_supplier_email_preview(self, supplier):
        from ipsol_comms.services.dispatch import _body_html, _rfq_subject
        row = next((s for s in self.get("suppliers") or [] if s.supplier == supplier), None)
        if row is None:
            frappe.throw("Choose a supplier on this RFQ")
        return {"message": _body_html(self, row), "subject": _rfq_subject(self)}
