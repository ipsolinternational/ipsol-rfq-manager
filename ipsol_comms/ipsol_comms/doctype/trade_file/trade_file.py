import frappe
from frappe.model.document import Document
from frappe.model.naming import make_autoname
from frappe.utils import nowdate


class TradeFile(Document):
    def autoname(self):
        existing = (self.case_no or "").strip()
        if existing:
            if frappe.db.exists("Trade File", existing):
                frappe.throw(f"Case number {existing} is already used.")
            self.name = existing
            return
        # One series shared by IPSOL and NIKEON: 26-01130, 26-01131 ...
        self.name = make_autoname(f"{nowdate()[2:4]}-.#####", doc=self)
