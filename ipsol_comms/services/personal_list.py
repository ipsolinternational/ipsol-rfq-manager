"""Permission-filtered Desk lists with unread state. Read state is shared by the team:
an email opened by anyone is read for everyone."""
import operator
import re

import frappe
from frappe.desk import reportview
from frappe.utils import cint

SCOPES = ("Opportunity", "Request for Quotation")
UNREAD = "custom_unread_emails"
COMPARISONS = {"=": operator.eq, "!=": operator.ne, ">": operator.gt,
               ">=": operator.ge, "<": operator.lt, "<=": operator.le}


def internal_sender_patterns():
    """LIKE patterns for senders that are our own team (company domains, extra
    configured domains/addresses and staff logins). Their emails are never
    unread: the conversation shows them as "from us" and never marks them."""
    try:
        from ipsol_comms.services.common import INTERNAL_DOMAINS, _configured_internal
        domains, addresses = _configured_internal()
    except Exception:
        INTERNAL_DOMAINS, domains, addresses = ("ipsol-intl.com", "ngt-fzco.ae"), (), ()
    patterns = ["%@" + d + "%" for d in sorted(set(INTERNAL_DOMAINS) | set(domains))]
    patterns += ["%" + a + "%" for a in sorted(addresses)]
    return patterns


def message_key(mail):
    """One key per real email: the Message-ID, else the Communication name."""
    from frappe.query_builder.functions import Coalesce, NullIf
    return Coalesce(NullIf(mail.message_id, ""), mail.name)


def counts_query(doctype):
    from frappe.query_builder.functions import Count

    link = frappe.qb.DocType("IPSOL Conversation Link")
    mail = frappe.qb.DocType("Communication")
    seen = frappe.qb.DocType("IPSOL Email Seen")
    seen_mail = frappe.qb.DocType("Communication").as_("seen_mail")
    # An email is read when ANY stored copy of it was opened. One email that
    # reached two company mailboxes is stored twice; the conversation shows
    # one copy, so opening it must clear both (matched by Message-ID).
    read = (frappe.qb.from_(seen).join(seen_mail).on(seen_mail.name == seen.communication)
            .where(seen.scope_doctype == doctype)
            .select(seen.scope_name, message_key(seen_mail).as_("mkey")).distinct()).as_("read_keys")
    key = message_key(mail)
    query = (frappe.qb.from_(link)
            .join(mail).on(mail.name == link.communication)
            .left_join(read).on((read.scope_name == link.scope_name) & (read.mkey == key))
            .where((link.scope_doctype == doctype) & (link.state == "Included")
                   & (link.is_internal == 0) & (mail.sent_or_received == "Received")
                   & (mail.communication_medium == "Email") & read.mkey.isnull()))
    # Emails from our own team (forwards, copies to a company mailbox) are
    # never shown as unread in the conversation, so never count them here.
    from frappe.query_builder.functions import Coalesce
    sender = Coalesce(mail.sender, "")
    for pattern in internal_sender_patterns():
        query = query.where(sender.not_like(pattern))
    return (query.groupby(link.scope_name)
            .select(link.scope_name, Count(key).distinct().as_("unread")))


def apply_counts(doctype, rows):
    if rows:
        link = frappe.qb.DocType("IPSOL Conversation Link")
        counts = dict(counts_query(doctype).where(link.scope_name.isin([r.name for r in rows])).run())
        for row in rows:
            row[UNREAD] = counts.get(row.name, 0)


def unread_filter(row, doctype):
    return isinstance(row, (list, tuple)) and len(row) >= 4 and list(row[:2]) == [doctype, UNREAD]


def page_query(args, count_only=False):
    from frappe.query_builder.functions import Coalesce
    from pypika import Order

    doctype = args.doctype
    if doctype not in SCOPES:
        frappe.throw("Unsupported communication list")
    filters = args.filters or []
    ordinary = [row for row in filters if not unread_filter(row, doctype)]
    # Desk appends a name tie-breaker when sorting by a custom field.
    sort_text = (args.order_by or "modified desc").split(",", 1)[0].strip()
    sort = re.fullmatch(r"(?:(?:`tab" + re.escape(doctype) + r"`|tab" + re.escape(doctype) +
                        r")\.)?`?(\w+)`?(?:\s+(asc|desc))?", sort_text, re.I)
    if not sort:
        frappe.throw("Choose one document field for list sorting")
    # Desk can persist its status selector under the virtual name status_field.
    field = "status" if sort[1] == "status_field" else sort[1]
    # Build the candidate subquery through Frappe so shares, roles, company
    # permissions and child-table filters are applied before we return names.
    fields = ["name"] if count_only or field in ("name", UNREAD) else ["name", field]
    allowed = reportview.execute(doctype, fields=fields, filters=ordinary, distinct=True,
                                 order_by=None, run=False).as_("permitted")
    counts = counts_query(doctype).as_("personal")
    unread = Coalesce(counts.unread, 0)
    query = (frappe.qb.from_(allowed).left_join(counts).on(allowed.name == counts.scope_name)
             .select(allowed.name, unread.as_("unread")))
    for row in filters:
        if unread_filter(row, doctype):
            op, value = row[2], row[3]
            if op == "between":
                bounds = frappe.parse_json(value) if isinstance(value, str) else value
                query = query.where(unread.between(int(bounds[0]), int(bounds[1])))
            elif op in COMPARISONS:
                query = query.where(COMPARISONS[op](unread, int(value)))
            else:
                frappe.throw("Choose a numeric comparison for Unread Emails")
    if count_only:
        return query.limit(cint(args.limit)) if cint(args.limit) > 0 else query

    primary = unread if field == UNREAD else allowed[field]
    direction = Order.asc if (sort[2] or "asc").lower() == "asc" else Order.desc
    # The chosen sort decides the order (newest inquiry on top with Created On
    # or Opportunity Date). Unread emails no longer lift old inquiries above new
    # ones; use the "Unread emails" button or sort by Unread Emails for that.
    return (query.orderby(primary, order=direction).orderby(allowed.name, order=direction)
            .limit(max(1, cint(args.page_length) or 20)).offset(max(0, cint(args.start))))


@frappe.whitelist()
def get():
    args = reportview.get_form_params()
    rows = page_query(args).run(as_dict=True)
    if not rows:
        return []
    # Hydrate the selected page using the stock endpoint to retain normal column
    # permissions, comment counts, linked titles and assignment avatars.
    names = [r.name for r in rows]
    original = frappe.local.form_dict
    try:
        frappe.local.form_dict = frappe._dict({key: original[key] for key in (
            "doctype", "fields", "filters", "group_by", "view",
            "with_comment_count", "with_link_titles") if key in original})
        filters = [r for r in (args.filters or []) if not unread_filter(r, args.doctype)]
        frappe.local.form_dict.update(filters=frappe.as_json(filters + [[args.doctype, "name", "in", names]]),
                                      order_by="name asc", start=0, page_length=len(names))
        data = reportview.get()
    finally:
        frappe.local.form_dict = original
    if data:
        index = data["keys"].index("name")
        ordered = {row[index]: row for row in data["values"]}
        unread_index = data["keys"].index(UNREAD) if UNREAD in data["keys"] else None
        data["values"] = []
        for row in rows:
            if row.name in ordered:
                values = ordered[row.name]
                if unread_index is not None:
                    values[unread_index] = row.unread
                data["values"].append(values)
    return data


@frappe.whitelist()
def get_count():
    from frappe.query_builder.functions import Count

    form = frappe.local.form_dict
    if form.doctype in SCOPES:
        filters = frappe.parse_json(form.get("filters") or "[]")
        if any(unread_filter(row, form.doctype) for row in filters):
            query = page_query(reportview.get_form_params(), count_only=True)
            return frappe.qb.from_(query.as_("matching_docs")).select(Count("*")).run()[0][0]
    return reportview.get_count()


def unread_total_query(doctype):
    from frappe.query_builder.functions import Count, Sum

    if doctype not in SCOPES:
        frappe.throw("Unsupported communication list")
    args = frappe._dict(doctype=doctype, filters=[[doctype, UNREAD, ">", 0]],
                        order_by="modified desc", limit=0)
    matching = page_query(args, count_only=True).as_("matching_docs")
    return frappe.qb.from_(matching).select(Count("*"), Sum(matching.unread))


@frappe.whitelist()
def unread_total(doctype):
    """Documents with unread email, and unread emails, for the signed-in user."""
    documents, emails = unread_total_query(doctype).run()[0]
    return {"documents": int(documents or 0), "emails": int(emails or 0)}
