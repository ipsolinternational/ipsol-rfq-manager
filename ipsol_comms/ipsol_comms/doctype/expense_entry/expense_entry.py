from frappe.model.document import Document

from ipsol_comms.services import accounting


class ExpenseEntry(Document):
    def validate(self):
        accounting.expense_validate(self)

    def on_submit(self):
        accounting.expense_submit(self)

    def on_cancel(self):
        accounting.expense_cancel(self)
