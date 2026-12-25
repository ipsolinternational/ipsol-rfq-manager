from frappe.model.document import Document

from ipsol_comms.services import shipping


class ShipmentFile(Document):
    def autoname(self):
        shipping.name_shipment(self)

    def validate(self):
        shipping.calculate(self)

    def on_update(self):
        shipping.on_shipment_update(self)
