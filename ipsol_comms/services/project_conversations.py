"""Project "Company Conversations": one tile per task (company), like RFQ supplier tiles.

Each Task can carry the company's email addresses (``custom_ipsol_email``). Every
email sent to or received from those addresses (or the company's own domain) is
linked to the task, whether it went through ERPNext or a synced mailbox, and the
task's conversation status moves on by itself:

    Not Contacted -> Awaiting Reply -> Replied / Documents Requested

"Registered" and "Rejected" are final and only set by hand.
"""

import re

import frappe
from frappe.utils import add_days, cint, get_datetime, now_datetime, strip_html

from ipsol_comms.services.common import addr_list, email_company, is_internal, unique_messages

SCOPE = "Task"
STATUSES = ("Not Contacted", "Awaiting Reply", "Replied", "Documents Requested", "Registered", "Rejected")
FINAL = {"Registered", "Rejected"}
CLOSED_PROJECT = ("Completed", "Cancelled")
# Shared mailbox providers: match the exact address, never the whole domain.
GENERIC_DOMAINS = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.uk", "hotmail.com", "outlook.com",
                   "live.com", "msn.com", "icloud.com", "me.com", "aol.com", "ymail.com", "proton.me",
                   "protonmail.com", "gmx.com", "zoho.com", "yandex.com", "mail.com"}
DOCUMENT_REQUEST = re.compile(
    r"(registration form|enlistment form|vendor (?:registration|enlistment|information) form|"
    r"pre-?qualification|questionnaire|required documents|documents? (?:required|needed|requested)|"
    r"please (?:provide|submit|share|send|fill)(?: us)?(?: the)? (?:following|below|required|attached|complete)|"
    r"fill (?:in|out) the|complete the attached)", re.I)


def _label(subject):
    return re.sub(r"^\s*vendor registration\s*[\u2013\-:]\s*", "", subject or "", flags=re.I).strip() or subject


def _domain(address):
    return address.rsplit("@", 1)[-1].lower() if "@" in address else ""


def match_keys(emails):
    """('addr', x) for every address, plus ('dom', d) for a company's own domain."""
    keys = set()
    for address in addr_list(emails):
        address = address.lower()
        if is_internal(address):
            continue
        keys.add(("addr", address))
        domain = _domain(address)
        if domain and domain not in GENERIC_DOMAINS:
            keys.add(("dom", domain))
    return keys


def _open_tasks():
    rows = frappe.db.sql("""
        SELECT t.name, t.project, t.company, t.custom_ipsol_email
        FROM `tabTask` t LEFT JOIN `tabProject` p ON p.name = t.project
        WHERE IFNULL(t.custom_ipsol_email, '') != '' AND t.status != 'Cancelled'
          AND IFNULL(p.status, 'Open') NOT IN %(closed)s
    """, {"closed": CLOSED_PROJECT}, as_dict=True)
    index = {}
    for row in rows:
        for key in match_keys(row.custom_ipsol_email):
            index.setdefault(key, set()).add(row.name)
    return index


def _thread_tasks(comm):
    from ipsol_comms.services.matching import _parent_communications
    parents = _parent_communications(comm)
    if not parents:
        return set()
    return set(frappe.get_all("IPSOL Conversation Link", filters={
        "scope_doctype": SCOPE, "communication": ["in", parents], "state": "Included"},
        pluck="scope_name", limit_page_length=50))


def tasks_for(comm, index=None):
    index = _open_tasks() if index is None else index
    found = {}
    external = [a for a in addr_list(comm.get("sender")) + addr_list(comm.get("recipients"))
                + addr_list(comm.get("cc")) if not is_internal(a)]
    for address in external:
        address = address.lower()
        for task in index.get(("addr", address), ()):
            found[task] = "company email address"
        for task in index.get(("dom", _domain(address)), ()):
            found.setdefault(task, "company email domain")
    if comm.get("reference_doctype") == SCOPE and comm.get("reference_name"):
        found[comm.reference_name] = "sent from the project"
    for task in _thread_tasks(comm):
        found.setdefault(task, "same email thread")
    return found


def link_communication(communication, index=None):
    from ipsol_comms.services.matching import ensure_link
    if not frappe.db.exists("Communication", communication):
        return []
    comm = frappe.get_doc("Communication", communication)
    if comm.communication_medium != "Email":
        return []
    linked = []
    for task, why in tasks_for(comm, index).items():
        company = frappe.db.get_value(SCOPE, task, "company") or email_company(comm)
        received = comm.sent_or_received == "Received" and not is_internal(comm.sender)
        ensure_link(comm.name, SCOPE, task, company, reason=why, state="Included",
                    internal=False, received=received)
        update_status(task)
        linked.append(task)
    return linked


def on_communication(doc, method=None):
    if doc.get("communication_medium") == "Email":
        frappe.enqueue("ipsol_comms.services.project_conversations.link_communication", queue="short",
                       communication=doc.name, enqueue_after_commit=True, deduplicate=True,
                       job_id="ipsol-project-match-" + doc.name)


def on_task_update(doc, method=None):
    old = doc.get_doc_before_save()
    if doc.get("custom_ipsol_email") and (not old or old.get("custom_ipsol_email") != doc.get("custom_ipsol_email")):
        frappe.enqueue("ipsol_comms.services.project_conversations.backfill", queue="long",
                       task=doc.name, enqueue_after_commit=True, deduplicate=True,
                       job_id="ipsol-project-backfill-" + doc.name)


def backfill(task, days=365):
    """Link the company's existing emails (last year) to a task."""
    emails = frappe.db.get_value(SCOPE, task, "custom_ipsol_email")
    keys = match_keys(emails)
    if not keys:
        return 0
    patterns = ["%" + (value if kind == "addr" else "@" + value) + "%" for kind, value in keys]
    since = add_days(now_datetime(), -int(days))
    clause = " OR ".join(["sender LIKE %s OR recipients LIKE %s OR cc LIKE %s"] * len(patterns))
    params = []
    for p in patterns:
        params += [p, p, p]
    names = frappe.db.sql(f"""SELECT name FROM `tabCommunication`
        WHERE communication_medium = 'Email' AND creation >= %s AND ({clause})
        ORDER BY creation DESC LIMIT 500""", [since] + params, pluck=True)
    index = {}
    for key in keys:
        index.setdefault(key, set()).add(task)
    count = 0
    for name in names:
        if task in link_communication(name, index):
            count += 1
    update_status(task)
    return count


def _messages(task):
    links = frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": SCOPE, "scope_name": task,
        "state": "Included"}, fields=["communication", "action_status"], limit_page_length=0)
    ids = list(unique_messages({x.communication for x in links}))
    comms = frappe.get_all("Communication", filters={"name": ["in", ids]}, fields=["name", "sender",
        "sent_or_received", "communication_date", "creation", "has_attachment", "subject"],
        limit_page_length=0) if ids else []
    return links, comms


def _is_reply(c):
    return c.sent_or_received == "Received" and not is_internal(c.sender)


def auto_status(current, replies, sent_any, reply_texts=()):
    """Pure rule: final statuses stay; otherwise the emails decide."""
    if current in FINAL:
        return current
    if replies:
        if current == "Documents Requested" or any(DOCUMENT_REQUEST.search(t or "") for t in reply_texts):
            return "Documents Requested"
        return "Replied"
    return "Awaiting Reply" if sent_any else "Not Contacted"


def update_status(task):
    current = frappe.db.get_value(SCOPE, task, "custom_ipsol_conv_status") or "Not Contacted"
    if current in FINAL:
        return current
    _, comms = _messages(task)
    replies = [c for c in comms if _is_reply(c)]
    texts = []
    if replies and current != "Documents Requested":
        for c in sorted(replies, key=lambda x: str(x.communication_date or x.creation), reverse=True)[:5]:
            content = frappe.db.get_value("Communication", c.name, "content") or ""
            texts.append((c.subject or "") + " " + strip_html(content)[:4000])
    new = auto_status(current, len(replies), bool(comms), texts)
    if new != current:
        frappe.db.set_value(SCOPE, task, "custom_ipsol_conv_status", new, update_modified=False)
    return new


@frappe.whitelist()
def project_tiles(project):
    doc = frappe.get_doc("Project", project)
    doc.check_permission("read")
    tasks = frappe.get_all(SCOPE, filters={"project": project, "status": ["!=", "Cancelled"]},
        fields=["name", "subject", "status", "is_group", "custom_ipsol_email", "custom_ipsol_conv_status",
                "exp_end_date", "company"], order_by="name asc", limit_page_length=0)
    for t in tasks:
        if not t.company and doc.company:
            # Tasks made outside the Project form can miss the company; the
            # reply window needs it to offer the company's mailboxes.
            frappe.db.set_value(SCOPE, t.name, "company", doc.company, update_modified=False)
            t.company = doc.company
    names = [t.name for t in tasks]
    links = frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": SCOPE, "scope_name": ["in", names],
        "state": "Included"}, fields=["scope_name", "communication", "action_status"],
        limit_page_length=0) if names else []
    unique = unique_messages({x.communication for x in links})
    links = [x for x in links if x.communication in unique]
    by_task = {}
    for x in links:
        by_task.setdefault(x.scope_name, []).append(x)
    ids = [x.communication for x in links]
    comms = {c.name: c for c in frappe.get_all("Communication", filters={"name": ["in", ids]},
        fields=["name", "sender", "sent_or_received", "communication_date", "creation", "has_attachment"],
        limit_page_length=0)} if ids else {}
    seen = {(r.scope_name, r.communication) for r in frappe.get_all("IPSOL Email Seen", filters={
        "scope_doctype": SCOPE, "scope_name": ["in", names]}, fields=["scope_name", "communication"],
        limit_page_length=0)} if names else set()
    today = now_datetime()
    tiles = []
    for t in tasks:
        rows = by_task.get(t.name, [])
        if t.is_group and not rows and not t.custom_ipsol_email:
            continue
        msgs = [comms[x.communication] for x in rows if x.communication in comms]
        replies = [m for m in msgs if _is_reply(m)]
        ours = [m for m in msgs if not _is_reply(m)]
        when = lambda m: str(m.communication_date or m.creation)
        latest = max(msgs, key=when, default=None)
        last_reply = max((when(m) for m in replies), default="")
        last_sent = max((when(m) for m in ours), default="")
        waiting = 0
        if last_sent and last_sent > last_reply:
            waiting = max(0, (today - get_datetime(last_sent)).days)
        tiles.append({"task": t.name, "company": _label(t.subject), "subject": t.subject,
            "email": t.custom_ipsol_email or "", "task_status": t.status, "due": str(t.exp_end_date or "")[:10],
            "status": t.custom_ipsol_conv_status or ("Awaiting Reply" if ours else "Not Contacted"),
            "replies": len(replies), "sent": len(ours), "total": len(msgs),
            "unread": sum((t.name, m.name) not in seen for m in replies),
            "needs_reply": sum(x.action_status == "Needs Reply" for x in rows),
            "has_attachment": any(m.has_attachment for m in replies),
            "last_activity": when(latest) if latest else "",
            "last_from_company": bool(latest and latest in replies),
            "first_sent": min((when(m) for m in ours), default=""),
            "last_reply": last_reply, "waiting_days": waiting})
    tiles.sort(key=lambda x: (x["unread"] > 0, x["last_activity"]), reverse=True)
    count = lambda s: sum(x["status"] == s for x in tiles)
    return {"tiles": tiles, "statuses": list(STATUSES), "company": doc.company,
            "counts": {"companies": len(tiles), "with_email": sum(bool(x["email"]) for x in tiles),
                       "unread": sum(x["unread"] for x in tiles),
                       **{s: count(s) for s in STATUSES}}}


@frappe.whitelist(methods=["POST"])
def set_status(task, status):
    if status not in STATUSES:
        frappe.throw("Unknown status")
    doc = frappe.get_doc(SCOPE, task)
    doc.check_permission("write")
    doc.db_set("custom_ipsol_conv_status", status)
    doc.add_comment("Comment", f"Conversation status set to {status}")
    return status


@frappe.whitelist(methods=["POST"])
def set_email(task, emails):
    from frappe.utils import validate_email_address
    doc = frappe.get_doc(SCOPE, task)
    doc.check_permission("write")
    clean = []
    for address in addr_list(emails):
        validate_email_address(address, throw=True)
        if address.lower() not in clean:
            clean.append(address.lower())
    if len(clean) > 10:
        frappe.throw("Maximum 10 addresses per company")
    doc.custom_ipsol_email = ", ".join(clean)
    doc.save()
    return {"email": doc.custom_ipsol_email}


@frappe.whitelist(methods=["POST"])
def rescan(project):
    doc = frappe.get_doc("Project", project)
    doc.check_permission("read")
    tasks = frappe.get_all(SCOPE, filters={"project": project, "custom_ipsol_email": ["is", "set"]}, pluck="name")
    for task in tasks:
        frappe.enqueue("ipsol_comms.services.project_conversations.backfill", queue="long", task=task,
                       deduplicate=True, job_id="ipsol-project-backfill-" + task)
    return len(tasks)
