from frappe.model.document import Document

from ipsol_comms.services import marketing


class MarketingBulletin(Document):
    def validate(self):
        marketing.bulletin_validate(self)
