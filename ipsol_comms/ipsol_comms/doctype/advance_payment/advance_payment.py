from frappe.model.document import Document

from ipsol_comms.services import payment_docs


class AdvancePayment(Document):
    def autoname(self):
        payment_docs.name_by_case(self, "ADV")

    def validate(self):
        payment_docs.fill_from_order(self)
        payment_docs.validate_advance(self)

    def on_update(self):
        payment_docs.link_to_order(self, "custom_advance_payment")
