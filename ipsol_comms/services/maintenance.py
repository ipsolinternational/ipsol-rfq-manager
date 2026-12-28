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
# Deleting through the Desk copies every row (a whole raw email for Unhandled
# Email) into the Deleted Document recycle bin. Copies of these logs are never
# restored, so they are removed too.
LOG_DOCTYPES = ("Unhandled Email", "Error Log", "Scheduled Job Log", "Route History")
LIMIT_MB = 700   # Frappe Cloud plan limit agreed with the user
WARN_MB = 600    # start the extra clean-up and warn before reaching the limit
FREE_MB = 20     # optimise a table when this much deleted space is held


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
    removed["Deleted Document (log copies)"] = frappe.db.count("Deleted Document",
        {"deleted_doctype": ["in", list(LOG_DOCTYPES)]})
    frappe.db.delete("Deleted Document", {"deleted_doctype": ["in", list(LOG_DOCTYPES)]})
    frappe.db.commit()
    for doctype, days in KEEP_DAYS.items():
        if not frappe.db.table_exists(doctype):
            continue
        cutoff = add_days(now_datetime(), -days)
        removed[doctype] = frappe.db.count(doctype, {"creation": ["<", cutoff]})
        frappe.db.delete(doctype, {"creation": ["<", cutoff]})
        frappe.db.commit()
    return removed


def table_sizes():
    """[(table, size_mb, free_mb)] for this site's database, largest first."""
    rows = frappe.db.sql("""
        SELECT table_name, (data_length + index_length) / 1048576, data_free / 1048576
        FROM information_schema.tables WHERE table_schema = DATABASE()
        ORDER BY (data_length + index_length) DESC""")
    return [(r[0], round(float(r[1] or 0), 1), round(float(r[2] or 0), 1)) for r in rows]


def optimize(min_free_mb=FREE_MB):
    """Give the space of deleted rows back (MariaDB keeps it until OPTIMIZE)."""
    done = []
    for table, _size, free in table_sizes():
        if free >= min_free_mb:
            frappe.db.sql_ddl(f"OPTIMIZE TABLE `{table}`")
            done.append(table)
    return done


def database_mb():
    return round(sum(size for _t, size, _f in table_sizes()), 1)


def size_guard():
    """Daily, after prune: keep the database under LIMIT_MB.

    Above WARN_MB it optimises every table holding deleted space and, if still
    above, tells the System Managers which tables are largest so they can act
    before the plan limit is reached.
    """
    size = database_mb()
    if size < WARN_MB:
        return {"size_mb": size}
    optimized = optimize(min_free_mb=1)
    size = database_mb()
    if size >= WARN_MB:
        top = ", ".join(f"{t} {s} MB" for t, s, _f in table_sizes()[:5])
        message = (f"Database is {size} MB (limit {LIMIT_MB} MB). Largest tables: {top}. "
                   "Old logs were already cleaned; consider archiving old files or upgrading the plan.")
        for user in frappe.get_all("Has Role", filters={"role": "System Manager", "parenttype": "User"},
                                   pluck="parent", limit_page_length=0):
            if user in ("Administrator", "Guest"):
                continue
            frappe.get_doc({"doctype": "Notification Log", "for_user": user, "type": "Alert",
                            "subject": "Database size warning", "email_content": message}).insert(
                ignore_permissions=True)
    return {"size_mb": size, "optimized": optimized}


def daily():
    """Scheduler entry: prune logs, optimise tables with freed space, check size."""
    removed = prune()
    optimized = optimize()
    return {"removed": removed, "optimized": optimized, **size_guard()}


@frappe.whitelist(methods=["POST"])
def prune_now():
    """Run the full cleanup immediately (System Manager)."""
    frappe.only_for("System Manager")
    return daily()
