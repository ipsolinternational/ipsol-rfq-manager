import frappe
from frappe.model.document import Document
from frappe.utils import getdate


class LetterofCredit(Document):
    def autoname(self):
        self.name = (self.lc_no or "").strip()

    def validate(self):
        if self.latest_shipment_date and self.expiry_date and \
                getdate(self.latest_shipment_date) > getdate(self.expiry_date):
            frappe.throw("Latest Shipment Date cannot be after the Expiry Date.")
        if self.sales_order:
            so = frappe.db.get_value("Sales Order", self.sales_order,
                                     ["customer", "company", "currency"], as_dict=True) or {}
            self.customer = self.customer or so.get("customer")
            self.company = self.company or so.get("company")
            self.currency = self.currency or so.get("currency")
            if frappe.get_meta("Sales Order").has_field("trade_file"):
                self.trade_file = frappe.db.get_value("Sales Order", self.sales_order, "trade_file")
        if not self.documents:
            for name, originals, copies in DEFAULT_DOCUMENTS:
                self.append("documents", {"document": name, "originals": originals, "copies": copies})

    def on_update(self):
        if self.sales_order and frappe.get_meta("Sales Order").has_field("custom_letter_of_credit"):
            if frappe.db.get_value("Sales Order", self.sales_order, "custom_letter_of_credit") != self.name:
                frappe.db.set_value("Sales Order", self.sales_order, "custom_letter_of_credit", self.name,
                                    update_modified=False)


DEFAULT_DOCUMENTS = [
    ("Commercial Invoice", 3, 3),
    ("Packing List", 3, 3),
    ("Bill of Lading / Airway Bill", 3, 0),
    ("Certificate of Origin", 1, 2),
    ("Mill Test Certificate (EN 10204 3.1)", 1, 1),
    ("Insurance Certificate / Policy", 0, 0),
]
