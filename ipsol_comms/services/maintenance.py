"""Keep the database inside the Frappe Cloud plan.

Unhandled Email was the largest table (about 440 MB): every incoming email is
saved as a Communication first, and only then does Frappe try to email the
document's followers. That last step fails when no default outgoing account
exists, and Frappe stores the WHOLE raw email again in Unhandled Email, even
though the email itself is already in ERPNext. Bounce notices land there too.

The daily prune removes only rows that carry nothing we need:
- Unhandled Email: bounces / auto-generated notices, and emails that are
  already saved as a Communication (same Message-ID). Anything genuinely not
  imported is kept so it can still be looked at.
- Error Log older than 7 days, Scheduled Job Log older than 3 days and Route
  History older than 30 days.
Document versions, sent-email copies and access logs (an audit trail of
prints/exports) are not touched.
"""
import frappe
from frappe.utils import add_days, now_datetime

BOUNCE_REASONS = ("delivery status notification", "null return-path", "auto-submitted")
KEEP_DAYS = {"Error Log": 7, "Scheduled Job Log": 3, "Route History": 30}


def is_bounce_reason(reason):
    text = str(reason or "").strip().lower()
    return any(text.startswith(prefix) for prefix in BOUNCE_REASONS)


def _prune_unhandled():
    bounce = " OR ".join(["LOWER(TRIM(ue.reason)) LIKE %s"] * len(BOUNCE_REASONS))
    params = [p + "%" for p in BOUNCE_REASONS]
    names = frappe.db.sql(f"""
        SELECT ue.name FROM `tabUnhandled Email` ue
        WHERE ({bounce})
           OR EXISTS (SELECT 1 FROM `tabCommunication` c WHERE c.message_id = ue.message_id)
           OR EXISTS (SELECT 1 FROM `tabCommunication` c
                      WHERE c.message_id = TRIM(BOTH '>' FROM TRIM(BOTH '<' FROM ue.message_id)))
    """, params, pluck=True)
    for start in range(0, len(names), 200):
        frappe.db.delete("Unhandled Email", {"name": ["in", names[start:start + 200]]})
        frappe.db.commit()
    return len(names)


def prune():
    """Daily: remove log rows we never need (see module docstring)."""
    removed = {"Unhandled Email": _prune_unhandled()}
    for doctype, days in KEEP_DAYS.items():
        if not frappe.db.table_exists(doctype):
            continue
        cutoff = add_days(now_datetime(), -days)
        removed[doctype] = frappe.db.count(doctype, {"creation": ["<", cutoff]})
        frappe.db.delete(doctype, {"creation": ["<", cutoff]})
        frappe.db.commit()
    return removed


@frappe.whitelist(methods=["POST"])
def prune_now():
    """Run the cleanup immediately (System Manager)."""
    frappe.only_for("System Manager")
    return prune()
