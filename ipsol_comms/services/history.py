"""Resumable, site-wide association of email already imported into Communication."""
import frappe
from frappe.utils import now_datetime

from ipsol_comms.services.common import key_for
from ipsol_comms.services.matching import process_communication, recount

DOCTYPE = "IPSOL Email Backfill"
RUN = "Opportunity and RFQ email history"
BATCH_SIZE = 40


def initialize_history():
    if not frappe.db.exists(DOCTYPE, RUN):
        frappe.get_doc({"doctype": DOCTYPE, "run_name": RUN, "status": "Running",
                        "snapshot_time": now_datetime(), "pass_number": 1}).insert(ignore_permissions=True)
    schedule_pending()


def schedule_pending():
    row = frappe.db.get_value(DOCTYPE, RUN, ["status", "pass_number", "cursor_name"], as_dict=True)
    if row and row.status == "Running":
        frappe.enqueue("ipsol_comms.services.history.process_batch", queue="long",
                       pass_number=row.pass_number, cursor=row.cursor_name or "",
                       enqueue_after_commit=True, deduplicate=True,
                       job_id=key_for("ipsol-email-history", row.pass_number, row.cursor_name))


def _batch_names(run):
    filters = {"communication_medium": "Email", "creation": ["<=", run.snapshot_time]}
    if run.cursor_name:
        filters["name"] = [">", run.cursor_name]
    if run.pass_number > 1:
        # Only reply chains can acquire new evidence from an earlier pass.
        filters["in_reply_to"] = ["is", "set"]
    return frappe.get_all("Communication", filters=filters, pluck="name",
                          order_by="name asc", limit_page_length=BATCH_SIZE)


def _included(names):
    if not names:
        return set()
    rows = frappe.get_all("IPSOL Conversation Link", filters={
        "communication": ["in", names], "state": "Included"},
        pluck="name", limit_page_length=0)
    return set(rows)


def _current(pass_number, cursor):
    # Holding the checkpoint row lock makes duplicate worker deliveries harmless.
    run = frappe.db.get_value(DOCTYPE, RUN, ["status", "snapshot_time", "pass_number",
        "cursor_name", "scanned", "links_added"], as_dict=True, for_update=True)
    if run and run.status == "Running" and run.pass_number == pass_number and (run.cursor_name or "") == cursor:
        return run


def process_batch(pass_number, cursor=""):
    run = _current(pass_number, cursor)
    if not run:
        return
    current = None
    try:
        names = _batch_names(run)
        before = _included(names)
        scopes = set()
        for current in names:
            process_communication(current, recount_scopes=scopes)
        for dt, name in sorted(scopes):
            recount(dt, name)
        added = (run.links_added or 0) + len(_included(names) - before)
        updates = {"scanned": (run.scanned or 0) + len(names), "links_added": added}
        if names:
            updates["cursor_name"] = names[-1]
        if len(names) < BATCH_SIZE:
            # Even if all roots were already linked, give their replies a full
            # pass. Repeat until out-of-order imported chains stop gaining links.
            if pass_number == 1 or added:
                updates.update(pass_number=pass_number + 1, cursor_name="", scanned=0, links_added=0)
            else:
                updates["status"] = "Completed"
        frappe.db.set_value(DOCTYPE, RUN, updates)
        schedule_pending()
    except Exception:
        trace = frappe.get_traceback()
        frappe.db.rollback()
        if _current(pass_number, cursor):
            frappe.log_error(title="IPSOL historical email backfill", message=trace)
            frappe.db.set_value(DOCTYPE, RUN, {"status": "Paused",
                "error_message": f"Pass {pass_number}, Communication {current or '(batch lookup)'}. See Error Log."})


@frappe.whitelist(methods=["POST"])
def resume():
    frappe.only_for("System Manager")
    status = frappe.db.get_value(DOCTYPE, RUN, "status", for_update=True)
    if status == "Paused":
        frappe.db.set_value(DOCTYPE, RUN, {"status": "Running", "error_message": ""})
    schedule_pending()
