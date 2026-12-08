from frappe.model.document import Document

from ipsol_comms.services.common import clear_internal_cache


class IPSOLCommsSettings(Document):
    def on_update(self):
        # Extra internal domains/addresses take effect immediately.
        clear_internal_cache()
