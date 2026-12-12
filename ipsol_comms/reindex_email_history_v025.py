"""Re-evaluate existing imported email once with the improved matching rules."""
import frappe
from frappe.utils import now_datetime
from ipsol_comms.services.history import DOCTYPE, RUN


def execute():
    if frappe.db.exists(DOCTYPE, RUN):
        frappe.db.set_value(DOCTYPE, RUN, {"status": "Running", "snapshot_time": now_datetime(),
            "pass_number": 1, "cursor_name": "", "scanned": 0, "links_added": 0, "error_message": ""})
    # after_migrate schedules the checkpoint after the schema update.
