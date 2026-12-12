from frappe.model.document import Document

from ipsol_comms.services import payments


class QuickPayment(Document):
    def validate(self):
        payments.quick_validate(self)

    def on_submit(self):
        payments.quick_submit(self)

    def on_cancel(self):
        payments.quick_cancel(self)
