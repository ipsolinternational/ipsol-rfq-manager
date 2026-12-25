from frappe.model.document import Document

from ipsol_comms.services import marketing


class CustomerVisit(Document):
    def validate(self):
        marketing.visit_validate(self)

    def on_update(self):
        marketing.visit_on_update(self)
