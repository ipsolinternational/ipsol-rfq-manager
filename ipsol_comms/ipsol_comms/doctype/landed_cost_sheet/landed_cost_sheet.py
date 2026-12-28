from frappe.model.document import Document


class LandedCostSheet(Document):
    def validate(self):
        from ipsol_comms.services import landed_cost

        landed_cost.calculate(self)
