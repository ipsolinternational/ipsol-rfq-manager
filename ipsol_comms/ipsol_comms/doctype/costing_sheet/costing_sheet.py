from frappe.model.document import Document

from ipsol_comms.services import costing


class CostingSheet(Document):
    def autoname(self):
        costing.name_costing_sheet(self)

    def validate(self):
        costing.calculate(self)
