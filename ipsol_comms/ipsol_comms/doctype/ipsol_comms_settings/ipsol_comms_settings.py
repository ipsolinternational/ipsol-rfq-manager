import frappe
from frappe.model.document import Document
from frappe.utils import cint, nowdate

from ipsol_comms.services.common import clear_internal_cache


class IPSOLCommsSettings(Document):
    def on_update(self):
        # Extra internal domains/addresses take effect immediately.
        clear_internal_cache()
        apply_next_case_number(cint(self.next_case_number))


def apply_next_case_number(next_number):
    """Move this year's case series so the next case gets `next_number`."""
    if next_number <= 0:
        return
    prefix = f"{nowdate()[2:4]}-"
    current = frappe.db.get_value("Series", prefix, "current", order_by="name")
    if current is None:
        frappe.db.sql("insert into `tabSeries` (name, current) values (%s, %s)", (prefix, next_number - 1))
    elif cint(current) < next_number - 1:
        frappe.db.sql("update `tabSeries` set current = %s where name = %s", (next_number - 1, prefix))
