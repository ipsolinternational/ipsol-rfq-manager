from frappe.model.document import Document

from ipsol_comms.services import payment_docs


class CADCollection(Document):
    def autoname(self):
        payment_docs.name_by_case(self, "CAD")

    def validate(self):
        payment_docs.fill_from_order(self)
        payment_docs.validate_cad(self)

    def on_update(self):
        payment_docs.link_to_order(self, "custom_cad_collection")
