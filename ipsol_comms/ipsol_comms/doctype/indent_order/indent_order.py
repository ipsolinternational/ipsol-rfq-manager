from frappe.model.document import Document

from ipsol_comms.services import accounting


class IndentOrder(Document):
    def autoname(self):
        accounting.indent_name(self)

    def validate(self):
        accounting.indent_validate(self)

    def on_update(self):
        accounting.indent_update(self)
