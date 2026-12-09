from frappe.model.document import Document

from ipsol_comms.services import outreach


class OutreachAccount(Document):
    def validate(self):
        outreach.account_validate(self)
