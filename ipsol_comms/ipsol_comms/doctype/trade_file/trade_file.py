import frappe
from frappe.model.document import Document

from ipsol_comms.services.case_status import case_no_from_opportunity


class TradeFile(Document):
    def autoname(self):
        number = (self.case_no or "").strip() or case_no_from_opportunity(self.opportunity)
        if not number:
            frappe.throw("A case needs its Opportunity.")
        if frappe.db.exists("Trade File", number):
            frappe.throw(f"Case number {number} is already used.")
        self.case_no = number
        self.name = number
