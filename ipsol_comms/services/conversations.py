"""Permission-checked conversation headers, body, tiles and management actions."""

import re
from datetime import timedelta

import frappe
from frappe.utils import get_datetime, get_fullname, now_datetime, strip_html
from frappe.utils.html_utils import sanitize_html

from ipsol_comms.services.common import CUSTOMER_DOCTYPES, CUSTOMER_SENDER_BLOCKED, customer_sender, addr_list, email_company, is_internal, key_for, outgoing_accounts, safe_scope, required_company_rfq_sender, same_company_group, unique_messages
from ipsol_comms.services.reference_rules import forwarded_customer_excerpt, reference_present, rfq_reference_variants
from ipsol_comms.services.matching import ensure_link, recount, _internal_message, internal_opportunity_companies


@frappe.whitelist()
def context(doctype, name):
    doc = safe_scope(doctype, name)
    company = doc.get("company")
    accounts = outgoing_accounts(company)
    preferred = required_company_rfq_sender(company) if doctype in ("Request for Quotation", "Purchase Order") else None
    if doctype in CUSTOMER_DOCTYPES:
        preferred = customer_sender(doctype, name)
        if preferred != "sales@ngt-fzco.ae":
            accounts = [a for a in accounts if (a.email_id or "").lower() not in CUSTOMER_SENDER_BLOCKED]
    if preferred and doctype == "Request for Quotation":
        # Only the mapped procurement account is offered for company RFQs.
        accounts = [account for account in accounts
                    if account.email_id and account.email_id.lower() == preferred]
    user_signature = frappe.db.get_value("User", frappe.session.user, "email_signature") or ""
    return {"company": company, "accounts": [{"name": a.name, "email": a.email_id,
        "signature": a.signature or "", "company": a.company} for a in accounts], "doctype": doctype,
        "preferred_sender": preferred, "name": name,
        # Shown only to its owner in the reply window's signature picker.
        "user_signature": user_signature,
        "user_full_name": get_fullname(frappe.session.user),
        "internal_addresses": sorted(_internal_hint())}


def _internal_hint():
    """Domains and addresses the reply window treats as our own team."""
    from ipsol_comms.services.common import INTERNAL_DOMAINS, _configured_internal
    domains, addresses = _configured_internal()
    return {"@" + d for d in set(INTERNAL_DOMAINS) | set(domains)} | set(addresses)



def _links(doctype, name, supplier=None, state="Included"):
    filters = {"scope_doctype": doctype, "scope_name": name, "state": state}
    if supplier is not None:
        filters["supplier"] = supplier
    return frappe.get_all("IPSOL Conversation Link", filters=filters,
                          fields=["name", "communication", "supplier", "action_status",
                                  "is_internal", "match_reason", "state"], limit_page_length=0)


def _creation_email(doc):
    if doc.get("custom_ipsol_creation_email"):
        return doc.custom_ipsol_creation_email
    # Older records predate explicit capture. Require a native incoming email
    # with the original subject recorded at intake, close to the insert time.
    if not doc.get("title") or not doc.creation:
        return None
    created = get_datetime(doc.creation)
    rows = frappe.get_all("Communication", filters={"communication_medium": "Email",
        "sent_or_received": "Received", "reference_doctype": "Opportunity",
        "reference_name": doc.name, "subject": doc.title,
        "creation": ["between", [created, created + timedelta(minutes=1)]]},
        pluck="name", limit_page_length=2)
    return rows[0] if len(rows) == 1 else None


def _base_headers(doctype, name, supplier, start, page_length, section=None):
    links = _links(doctype, name, supplier)
    intake = (_creation_email(frappe.get_doc("Opportunity", name))
              if section == "internal" and doctype == "Opportunity" else None)
    if section == "internal":
        # RFQ emails between our team, with no uniquely identified supplier,
        # are kept in a separate internal conversation instead of disappearing.
        links = [x for x in links if x.communication == intake or
                 (x.is_internal and (doctype == "Opportunity" or not x.supplier))]
    elif section == "customer":
        # The original customer message embedded inside the first internal
        # CRM forward is displayed in Customer Threads as a clearly labelled
        # forwarded copy. The actual internal forward also remains in Internal.
        links = [x for x in links if not x.is_internal or
                 (x.is_internal and "forwarded customer inquiry" in (x.match_reason or ""))]
    by_comm = {r.communication: r for r in links}
    ids = list(unique_messages(by_comm))
    if not ids:
        return [], 0
    names = frappe.get_all("Communication", filters={"name": ["in", ids],
        "communication_medium": "Email"}, fields=["name", "sender", "sender_full_name", "recipients",
        "cc", "subject", "sent_or_received", "communication_date", "creation", "has_attachment",
        "in_reply_to", "message_id"], order_by="communication_date desc, creation desc, name desc", limit_start=start,
        limit_page_length=page_length)
    seen = {r.communication for r in frappe.get_all("IPSOL Email Seen", filters={
        "scope_doctype": doctype, "scope_name": name, "communication": ["in", [x.name for x in names]]},
        fields=["communication"], limit_page_length=0)} if names else set()
    result = []
    for item in names:
        link = by_comm[item.name]
        from_us = bool(item.sent_or_received == "Sent" or is_internal(item.sender))
        item.update({"supplier": link.supplier, "action_status": link.action_status,
                     "is_internal": link.is_internal, "is_intake": item.name == intake, "match_reason": link.match_reason,
                     "forwarded_copy": bool(section == "customer" and link.is_internal and "forwarded customer inquiry" in (link.match_reason or "")),
                     # Our own team wrote it (sent from ERPNext or from a staff mailbox).
                     "from_us": from_us,
                     "unread": bool(item.sent_or_received == "Received" and not link.is_internal
                                    and not from_us and item.name not in seen)})
        result.append(item)
    return result, len(ids)


@frappe.whitelist()
def headers(doctype, name, supplier=None, start=0, page_length=30, section=None):
    doc = safe_scope(doctype, name)
    start, page_length = int(start), min(100, int(page_length))
    if start < 0 or page_length < 1:
        frappe.throw("Invalid pagination")
    if doctype == "Request for Quotation" and supplier and supplier not in [r.supplier for r in doc.suppliers]:
        frappe.throw("Supplier not on RFQ")
    rows, total = _base_headers(doctype, name, supplier, start, page_length, section)
    return {"rows": rows, "total": total, "next": start + len(rows) if start + len(rows) < total else None}


@frappe.whitelist()
def message(doctype, name, communication, supplier=None, section=None):
    doc = safe_scope(doctype, name)
    filters = {"scope_doctype": doctype, "scope_name": name,
               "communication": communication, "state": "Included"}
    if doctype == "Request for Quotation":
        filters["supplier"] = supplier
    link = frappe.get_all("IPSOL Conversation Link", filters=filters, fields=["name", "is_internal", "match_reason"], limit_page_length=1)
    if not link:
        frappe.throw("Message does not belong to this conversation", frappe.PermissionError)
    comm = frappe.get_doc("Communication", communication)
    # Recheck account scope even for a manually linked message.
    mailbox_company = email_company(comm)
    if not same_company_group(doc.get("company"), mailbox_company) and not (
        doctype == "Opportunity" and link[0].is_internal and _internal_message(comm)
        and doc.company in internal_opportunity_companies(comm, mailbox_company)
    ):
        frappe.throw("Message belongs to a different company", frappe.PermissionError)
    original_html = comm.content or ""
    if section == "customer" and doctype == "Opportunity" and link[0].is_internal:
        from bs4 import BeautifulSoup
        from frappe.utils import escape_html

        if "forwarded customer inquiry" not in (link[0].match_reason or ""):
            frappe.throw("This email belongs to the internal conversation")
        plain = original_html
        if re.search(r"<(?:div|p|br|html|span|table)\b", original_html, re.I):
            plain = BeautifulSoup(original_html, "html.parser").get_text("\n")
        sender, excerpt = forwarded_customer_excerpt(plain, comm.subject)
        return {"name": comm.name, "sender": sender, "subject": comm.subject, "attachments": [],
                "html": "<div style='white-space:pre-wrap'>" + escape_html(excerpt or
                    "Original customer text could not be separated. Open Internal Team Email Threads to review the forward.") + "</div>"}
    if not re.search(r"<\s*[a-z][^>]*>", original_html, flags=re.I):
        from frappe.utils import escape_html
        original_html = "<div style='white-space:pre-wrap'>" + escape_html(original_html) + "</div>"
    html = sanitize_html(original_html)
    files = frappe.get_list("File", filters={"attached_to_doctype": "Communication",
        "attached_to_name": comm.name}, fields=["name", "file_name", "file_url", "is_private", "file_size"],
        order_by="creation asc", limit_page_length=60)
    attachments = [f for f in files if not _is_email_decoration(f)]
    return {"name": comm.name, "html": html, "attachments": attachments,
            "hidden_images": len(files) - len(attachments),
            "subject": comm.subject, "sender": comm.sender,
            "recipients": comm.recipients, "cc": comm.cc, "communication_date": comm.communication_date}


def _with_copies(doctype, name, communications):
    """Add the other stored copies of the same emails (same Message-ID) that are
    linked to this document, so read / unread applies to the email, not to one
    mailbox's copy of it."""
    names = set(communications)
    ids = {str(m or "").strip() for m in frappe.get_all("Communication",
           filters={"name": ["in", list(names)]}, pluck="message_id", limit_page_length=0)} - {""}
    if not ids:
        return names
    copies = frappe.get_all("Communication", filters={"message_id": ["in", list(ids)]},
                            pluck="name", limit_page_length=0)
    linked = frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": doctype,
        "scope_name": name, "state": "Included", "communication": ["in", copies]},
        pluck="communication", limit_page_length=0) if copies else []
    return names | set(linked)


@frappe.whitelist(methods=["POST"])
def mark_seen(doctype, name, communications):
    safe_scope(doctype, name)
    names = frappe.parse_json(communications)
    if not isinstance(names, list) or not 1 <= len(names) <= 100:
        frappe.throw("Select 1 to 100 messages")
    allowed = set(frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": doctype,
        "scope_name": name, "state": "Included", "communication": ["in", names]},
        pluck="communication", limit_page_length=0))
    for communication in set(names):
        if communication not in allowed:
            frappe.throw("Message not linked to this document", frappe.PermissionError)
    names = _with_copies(doctype, name, names)
    saved = 0
    for communication in names:
        key = key_for(doctype, name, communication, frappe.session.user)
        if not frappe.db.exists("IPSOL Email Seen", key):
            frappe.get_doc({"doctype": "IPSOL Email Seen", "unique_key": key,
                "communication": communication, "scope_doctype": doctype,
                "scope_name": name, "user": frappe.session.user}).insert(ignore_permissions=True, ignore_if_duplicate=True)
            saved += 1
    _sync_team_read(doctype, name, set(names), read=True)
    frappe.publish_realtime("ipsol_comms_counter_update", {"doctype": doctype}, after_commit=True)
    return {"marked": saved}


def mark_answered(doctype, name, communications, supplier=None, include_earlier=False):
    """Clear "Needs reply" after our team answered.

    With include_earlier, every older email still waiting in the same
    conversation (on an RFQ: the same supplier) is answered by this reply too.
    """
    targets = set(communications)
    if include_earlier and targets:
        latest = max((str(d) for d in frappe.get_all("Communication", filters={"name": ["in", list(targets)]},
                      pluck="communication_date", limit_page_length=0) if d), default=None)
        filters = {"scope_doctype": doctype, "scope_name": name, "action_status": "Needs Reply",
                   "state": "Included"}
        if doctype == "Request for Quotation":
            filters["supplier"] = supplier
        waiting = frappe.get_all("IPSOL Conversation Link", filters=filters, pluck="communication",
                                 limit_page_length=0)
        if latest and waiting:
            targets.update(frappe.get_all("Communication", filters={"name": ["in", waiting],
                "communication_date": ["<=", latest]}, pluck="name", limit_page_length=0))
    filters = {"scope_doctype": doctype, "scope_name": name, "communication": ["in", list(targets)],
               "action_status": "Needs Reply"}
    if doctype == "Request for Quotation" and supplier:
        filters["supplier"] = supplier
    rows = frappe.get_all("IPSOL Conversation Link", filters=filters, pluck="name", limit_page_length=0)
    for row in rows:
        frappe.db.set_value("IPSOL Conversation Link", row, "action_status", "Replied",
                            update_modified=False)
    return len(rows)


def _sync_team_read(doctype, name, communications, read):
    """Keep the stored Opportunity/RFQ unread counter in step with opened emails."""
    legacy = "custom_customer_read" if doctype == "Opportunity" else "custom_rfq_read"
    if frappe.get_meta("Communication").has_field(legacy):
        for communication in communications:
            frappe.db.set_value("Communication", communication, legacy, 1 if read else 0,
                                update_modified=False)
    from ipsol_comms.services.matching import recount
    recount(doctype, name)


@frappe.whitelist(methods=["POST"])
def mark_unseen(doctype, name, communication=None, communications=None):
    """Mark one or several emails unread again for the whole team (read state is shared)."""
    safe_scope(doctype, name)
    names = frappe.parse_json(communications) if communications else [communication]
    if not isinstance(names, list) or not 1 <= len(names) <= 100 or not all(names):
        frappe.throw("Select 1 to 100 messages")
    allowed = set(frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": doctype,
        "scope_name": name, "state": "Included", "communication": ["in", names]},
        pluck="communication", limit_page_length=0))
    for item in set(names):
        if item not in allowed:
            frappe.throw("Message not linked to this document", frappe.PermissionError)
    names = _with_copies(doctype, name, names)
    for item in names:
        # Read state is shared by the team: unread again for everyone.
        for key in frappe.get_all("IPSOL Email Seen", filters={"scope_doctype": doctype,
                "scope_name": name, "communication": item}, pluck="name", limit_page_length=0):
            frappe.delete_doc("IPSOL Email Seen", key, ignore_permissions=True)
    _sync_team_read(doctype, name, set(names), read=False)
    frappe.publish_realtime("ipsol_comms_counter_update", {"doctype": doctype}, after_commit=True)
    return {"unread": len(set(names))}


@frappe.whitelist(methods=["POST"])
def set_team_action(doctype, name, communication, status, supplier=None):
    safe_scope(doctype, name, "write")
    if status not in ("Needs Reply", "Replied", "No Action"):
        frappe.throw("Invalid action status")
    rows = frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": doctype,
        "scope_name": name, "communication": communication, "supplier": supplier,
        "state": "Included"}, fields=["name"], limit_page_length=1)
    if not rows:
        frappe.throw("No matching included email")
    frappe.db.set_value("IPSOL Conversation Link", rows[0].name, "action_status", status)
    return {"status": status}


@frappe.whitelist(methods=["POST"])
def manual_link(doctype, name, communication, action, supplier=None, reason=None):
    doc = safe_scope(doctype, name, "write")
    if action not in ("Included", "Excluded", "Review"):
        frappe.throw("Invalid link action")
    if (doctype == "Request for Quotation" and supplier is not None and
            supplier not in [r.supplier for r in doc.suppliers]):
        frappe.throw("Choose a supplier from this RFQ")
    comm = frappe.get_doc("Communication", communication)
    mailbox_company = email_company(comm)
    shared_link = (not same_company_group(doc.company, mailbox_company) and doctype == "Opportunity"
                   and frappe.db.exists("IPSOL Conversation Link", {
                       "scope_doctype": doctype, "scope_name": name, "communication": communication,
                       "is_internal": 1})
                   and doc.company in internal_opportunity_companies(comm, mailbox_company))
    if comm.communication_medium != "Email" or (
            not same_company_group(doc.company, mailbox_company) and not shared_link):
        frappe.throw("Cannot link an email from another company", frappe.PermissionError)
    internal = _internal_message(comm)
    if action == "Included" and doctype == "Request for Quotation" and not supplier and not internal:
        frappe.throw("Choose a supplier for this external RFQ email")
    explanation = (reason or "manual review").strip()[:200]
    # A manual exclusion records a scope-wide tombstone, so subsequent subject
    # searches, new supplier identity evidence and scheduled backfills cannot
    # silently relink the unwanted message under another supplier.
    guard_key = key_for(communication, doctype, name, "-")
    if action == "Included":
        guard = frappe.db.exists("IPSOL Conversation Link", {
            "name": guard_key, "state": "Excluded", "match_reason": ["like", "Manual Unlink:%"]})
        if guard:
            frappe.db.set_value("IPSOL Conversation Link", guard,
                {"state": "Review", "match_reason": "Manually restored; superseded exclusion"})
    # Supersede old guesses without deleting audit records. A message may belong
    # to only one supplier tile within an RFQ at a time.
    previous = frappe.get_all("IPSOL Conversation Link", filters={
        "scope_doctype": doctype, "scope_name": name, "communication": communication,
        "state": ["in", ["Included", "Review"]]},
        fields=["name", "supplier"], limit_page_length=100)
    target_key = key_for(communication, doctype, name, "-" if action == "Excluded" else supplier or "-")
    for old in previous:
        if old.name != target_key:
            frappe.db.set_value("IPSOL Conversation Link", old.name, "state", "Excluded")
    if action == "Excluded":
        explanation = "Manual Unlink: " + explanation
        supplier = None
    link = ensure_link(communication, doctype, name, doc.company, supplier,
                       explanation, action, internal,
                       received=comm.sent_or_received == "Received")
    changes = {"state": action, "match_reason": explanation, "is_internal": int(internal)}
    if action == "Included" and comm.sent_or_received == "Received" and not internal:
        changes["action_status"] = "Needs Reply"
    link.db_set(changes)
    from frappe.utils import escape_html
    doc.add_comment("Comment", escape_html(
        f"Conversation email {communication}: {action}; {explanation}; supplier: {supplier or '-'}"))
    recount(doctype, name)
    return {"state": action, "link": link.name}


@frappe.whitelist()
def excluded_headers(doctype, name):
    """User-reversible manual exclusions; never delete Communication records."""
    doc = safe_scope(doctype, name)
    rows = frappe.get_all("IPSOL Conversation Link", filters={
        "scope_doctype": doctype, "scope_name": name,
        "state": "Excluded", "supplier": ["is", "not set"],
        "match_reason": ["like", "Manual Unlink:%"]},
        fields=["communication", "match_reason", "is_internal"], limit_page_length=100)
    if not rows:
        return []
    names = [r.communication for r in rows]
    messages = frappe.get_list("Communication", filters={"name": ["in", names],
        "communication_medium": "Email"},
        fields=["name", "sender", "subject", "communication_date", "email_account", "company"],
        limit_page_length=100)
    flagged = {row.communication: bool(row.is_internal) for row in rows}
    return [{**dict(row), "is_internal": flagged.get(row.name, False)}
            for row in messages if same_company_group(doc.company, email_company(row))]


@frappe.whitelist()
def candidates(doctype, name, term):
    doc = safe_scope(doctype, name)
    term = (term or "").strip()
    if len(term) < 4 or len(term) > 80:
        frappe.throw("Search term must have 4-80 characters")
    from frappe.utils import strip_html
    from ipsol_comms.services.reference_rules import reference_present
    terms = rfq_reference_variants(term) if doctype == "Request for Quotation" else [term]
    exact = bool(re.search(r"\d", term))
    matches = {}
    for token in terms:
        for field in ("subject", "content"):
            offset = 0
            while len(matches) < 80:
                rows = frappe.get_list("Communication", filters={"communication_medium": "Email",
                    field: ["like", "%" + token + "%"]}, fields=["name", "sender", "recipients", "cc",
                    "subject", "content", "communication_date", "email_account", "company",
                    "reference_doctype", "reference_name"], order_by="creation desc, name desc",
                    limit_start=offset, limit_page_length=80)
                for row in rows:
                    plain = strip_html(row.get(field) or "")
                    found = reference_present(plain, token) if exact else token.casefold() in plain.casefold()
                    if found and same_company_group(doc.company, email_company(row)):
                        matches[row.name] = {k: row.get(k) for k in ("name","sender","subject","communication_date")}
                if len(rows) < 80:
                    break
                offset += len(rows)
    return sorted(matches.values(), key=lambda r: str(r["communication_date"] or ""), reverse=True)[:80]


def _unmatched_headers(doc, all_ids):
    review_ids = {r.communication for r in _links(doc.doctype, doc.name, state="Review")}
    review_ids.difference_update(all_ids)
    review_rows = frappe.get_all("Communication", filters={"name": ["in", list(review_ids)],
        "communication_medium": "Email"}, fields=["name", "subject", "sender", "recipients", "cc",
        "communication_date", "creation", "email_account", "company", "reference_doctype", "reference_name",
        "sent_or_received", "content"], limit_page_length=0) if review_ids else []
    refs = (rfq_reference_variants(doc.name, doc.get("custom_internal_rfq_no"))
            if doc.doctype == "Request for Quotation" else [])
    # On an RFQ only incoming email from outside the company that names this
    # RFQ (full ID or number) needs a supplier: our own sent emails already
    # belong to the supplier they were sent to.
    def needs_review(r):
        if doc.doctype == "Request for Quotation":
            text = (r.subject or "") + " " + strip_html(r.content or "")[:20000]
            return (r.sent_or_received == "Received" and not is_internal(r.sender)
                    and any(reference_present(text, ref) for ref in refs))
        return True
    unmatched = [{"name": r.name, "subject": r.subject, "sender": r.sender,
                  "date": str(r.communication_date or r.creation)} for r in review_rows
                 if needs_review(r) and same_company_group(doc.company, email_company(r))]
    unmatched.sort(key=lambda r: (r["date"], r["name"]), reverse=True)
    return unmatched


@frappe.whitelist()
def opportunity_rfqs(opportunity):
    """RFQs issued against an inquiry (and its linked IPSOL/NIKEON inquiry), one summary row each.

    Light by design: counters already stored on the RFQ plus two grouped counts,
    so the Opportunity tab strip loads instantly; conversations load per RFQ on click.
    """
    doc = safe_scope("Opportunity", opportunity)
    opps = [doc.name] + ([doc.custom_linked_inquiry] if doc.get("custom_linked_inquiry") else [])
    rows = frappe.get_list("Request for Quotation",
        filters={"opportunity": ["in", opps], "docstatus": ["<", 2]},
        fields=["name", "opportunity", "company", "docstatus", "transaction_date", "schedule_date",
                "custom_rfq_product_name", "custom_ipsol_supplier_total", "custom_ipsol_responded_suppliers",
                "custom_unread_emails", "custom_last_email_received", "custom_ipsol_cst_status"],
        order_by="creation desc", limit_page_length=200)
    names = [r.name for r in rows]
    status = {}
    if names:
        for x in frappe.get_all("Request for Quotation Supplier", filters={"parent": ["in", names],
                "parenttype": "Request for Quotation"},
                fields=["parent", "custom_ipsol_response_status"], limit_page_length=0):
            st = status.setdefault(x.parent, {})
            key = x.custom_ipsol_response_status or "Awaiting Reply"
            st[key] = st.get(key, 0) + 1
    pending = {}
    if names and frappe.has_permission("IPSOL Email Delivery", ptype="read"):
        for x in frappe.get_all("IPSOL Email Delivery", filters={"rfq": ["in", names], "state": "Pending"},
                fields=["rfq"], limit_page_length=0):
            pending[x.rfq] = pending.get(x.rfq, 0) + 1
    out = []
    for r in rows:
        st = status.get(r.name, {})
        out.append({**r, "suppliers": sum(st.values()) or r.custom_ipsol_supplier_total or 0,
                    "quoted": st.get("Quotation Received", 0), "statuses": st,
                    "unread": r.custom_unread_emails or 0, "pending": pending.get(r.name, 0),
                    "linked": r.opportunity != doc.name})
    return {"rfqs": out, "unread": sum(x["unread"] for x in out)}


@frappe.whitelist()
def supplier_tiles(rfq):
    """Everything the RFQ supplier tiles show, one entry per supplier on the RFQ."""
    from frappe.utils import add_days, get_datetime

    doc = safe_scope("Request for Quotation", rfq)
    links = _links("Request for Quotation", rfq)
    unique = unique_messages({r.communication for r in links})
    links = [r for r in links if r.communication in unique]
    link_map = {}
    for row in links:
        if row.supplier:
            link_map.setdefault(row.supplier, []).append(row)
    all_ids = [r.communication for r in links]
    comms = frappe.get_all("Communication", filters={"name": ["in", all_ids]},
        fields=["name", "sender", "sent_or_received", "communication_date", "creation", "has_attachment"],
        limit_page_length=0) if all_ids else []
    by_name = {c.name: c for c in comms}
    seen = {r.communication for r in frappe.get_all("IPSOL Email Seen", filters={
        "scope_doctype": "Request for Quotation", "scope_name": rfq},
        fields=["communication"], limit_page_length=0)}
    quotes = frappe.get_all("Supplier Quotation Item", filters={"request_for_quotation": rfq},
        fields=["parent"], limit_page_length=0)
    qparents = list({q.parent for q in quotes})
    qs = frappe.get_list("Supplier Quotation", filters={"name": ["in", qparents],
        "company": doc.company, "docstatus": ["<", 2]},
        fields=["name", "supplier", "docstatus"], limit_page_length=0) if qparents else []
    by_supplier_q = {}
    for q in qs:
        by_supplier_q.setdefault(q.supplier, []).append(q)
    can_see_delivery = frappe.has_permission("IPSOL Email Delivery", ptype="read")
    deliveries = frappe.get_list("IPSOL Email Delivery", filters={"rfq": rfq},
        fields=["supplier", "stage", "state", "sent_at", "creation"], order_by="creation asc",
        limit_page_length=0) if can_see_delivery else []
    by_supplier_d = {}
    for d in deliveries:
        by_supplier_d.setdefault(d.supplier, []).append(d)
    conf = frappe.get_cached_doc("IPSOL Comms Settings")
    first_days = int(conf.first_reminder_days or 3)
    second_days = int(conf.second_reminder_days or 7)
    health = {r.name: r.custom_ipsol_email_health for r in frappe.get_all("Supplier",
        filters={"name": ["in", [r.supplier for r in doc.suppliers if r.supplier]]},
        fields=["name", "custom_ipsol_email_health"], limit_page_length=0)} if doc.suppliers else {}

    tiles = []
    for row in doc.suppliers:
        links_for = link_map.get(row.supplier, [])
        messages = [by_name[x.communication] for x in links_for if x.communication in by_name]
        replies = [m for m in messages if m.sent_or_received == "Received" and not is_internal(m.sender)]
        unread = [m for m in replies if m.name not in seen]
        latest = max(messages, key=lambda m: str(m.communication_date or m.creation), default=None)
        sent = by_supplier_d.get(row.supplier, [])
        initial = next((d for d in sent if d.stage == "Initial" and d.state == "Sent"), None)
        reminders = [{"stage": d.stage, "state": d.state, "sent_at": str(d.sent_at or "")}
                     for d in sent if d.stage in ("Reminder 1", "Reminder 2")]
        sent_stages = {r["stage"] for r in reminders if r["state"] == "Sent"}
        next_reminder = None
        if not replies and initial and initial.sent_at and conf.reminders_enabled:
            if "Reminder 1" not in sent_stages:
                next_reminder = str(add_days(get_datetime(initial.sent_at), first_days))[:16]
            elif "Reminder 2" not in sent_stages:
                next_reminder = str(add_days(get_datetime(initial.sent_at), second_days))[:16]
        bounced = (health.get(row.supplier) == "Permanent Reject"
                   or any(d.state == "Rejected" for d in sent))
        tiles.append({"supplier": row.supplier, "email": row.email_id,
            "status": row.get("custom_ipsol_response_status") or "Awaiting Reply",
            "replies": len(replies), "total": len(messages), "unread": len(unread),
            "has_attachment": any(m.has_attachment for m in replies),
            "needs_reply": sum(x.action_status == "Needs Reply" for x in links_for),
            "last_activity": str(latest.communication_date or latest.creation) if latest else "",
            "last_from_supplier": bool(latest and latest in replies),
            "first_sent": str(initial.sent_at) if initial and initial.sent_at else "",
            "last_reply": max((str(m.communication_date or m.creation) for m in replies), default=""),
            "reminders": reminders, "reminders_sent": len(sent_stages), "next_reminder": next_reminder,
            "bounced": bool(bounced), "quotations": by_supplier_q.get(row.supplier, []),
            })
    # Unread first, then the newest activity (incoming or outgoing).
    tiles.sort(key=lambda x: (x["unread"] > 0, x["last_activity"]), reverse=True)
    unmatched = _unmatched_headers(doc, all_ids)
    item_groups = sorted({g for g in (i.get("item_group") or frappe.get_cached_value("Item", i.item_code, "item_group")
                                      for i in doc.items if i.get("item_code")) if g})
    return {"tiles": tiles, "unmatched": unmatched, "item_groups": item_groups,
            "reminders_enabled": bool(conf.reminders_enabled), "sending_enabled": bool(conf.dispatch_enabled),
            "delivery_counts": {}, "references": rfq_reference_variants(doc.name, doc.get("custom_internal_rfq_no")),
            "counts": {"unmatched": len(unmatched), "suppliers": len(tiles),
                       "responded": sum(x["replies"] > 0 for x in tiles),
                       "unread": sum(x["unread"] for x in tiles),
                       "quotations": sum(len(x["quotations"]) for x in tiles),
                       "awaiting": sum(x["replies"] == 0 for x in tiles)}}


@frappe.whitelist()
def customer_summary(opportunity):
    doc = safe_scope("Opportunity", opportunity)
    links = _links("Opportunity", opportunity)
    linked_ids = [x.communication for x in links]
    unique = unique_messages(linked_ids)
    links = [x for x in links if x.communication in unique]
    all_ids = [x.communication for x in links]
    received = frappe.get_all("Communication", filters={"name": ["in", all_ids],
        "sent_or_received": "Received"}, fields=["name", "sender"], limit_page_length=0) if all_ids else []
    external = {x.name for x in received if not is_internal(x.sender)}
    seen = {x.communication for x in frappe.get_all("IPSOL Email Seen", filters={
        "scope_doctype": "Opportunity", "scope_name": opportunity},
        fields=["communication"], limit_page_length=0)}
    intake = _creation_email(doc)
    return {"unmatched": _unmatched_headers(doc, linked_ids), "total": len(links), "customer_received": len(external),
        "unread": len(external - seen),
        "needs_reply": sum(x.action_status == "Needs Reply" for x in links if x.communication in external),
        "internal": sum(1 for x in links if x.is_internal or x.communication == intake),
        "forwarded_customer": sum(x.is_internal and "forwarded customer inquiry" in (x.match_reason or "") for x in links),
        "review": frappe.db.count("IPSOL Conversation Link", {"scope_doctype": "Opportunity",
            "scope_name": opportunity, "state": "Review"})}


@frappe.whitelist(methods=["POST"])
def attach_offer(rfq, supplier, quotation, communication):
    source = safe_scope("Request for Quotation", rfq, "write")
    quote = frappe.get_doc("Supplier Quotation", quotation)
    quote.check_permission("write")
    if quote.docstatus != 0 or quote.company != source.company or quote.supplier != supplier:
        frappe.throw("Choose a matching draft Supplier Quotation")
    valid_items = frappe.get_all("Supplier Quotation Item", filters={"parent": quotation,
        "request_for_quotation": rfq}, fields=["name"], limit_page_length=1)
    if not valid_items:
        frappe.throw("Supplier Quotation is not linked to this RFQ")
    linked = frappe.db.exists("IPSOL Conversation Link", {"scope_doctype": "Request for Quotation",
        "scope_name": rfq, "supplier": supplier, "communication": communication, "state": "Included"})
    if not linked:
        frappe.throw("Supplier email is not linked to the quotation's RFQ tile")
    rows = frappe.get_all("File", filters={"attached_to_doctype": "Communication",
        "attached_to_name": communication}, fields=["name", "file_url", "file_name", "file_size"],
        limit_page_length=30)
    linked_urls = set(frappe.get_all("File", filters={"attached_to_doctype": "Supplier Quotation",
        "attached_to_name": quotation}, pluck="file_url", limit_page_length=0))
    copied = 0
    for row in rows:
        if row.file_url in linked_urls or _is_email_decoration(row):
            continue
        original = frappe.get_doc("File", row.name)
        duplicate = frappe.copy_doc(original)
        duplicate.name = None
        duplicate.attached_to_doctype = "Supplier Quotation"
        duplicate.attached_to_name = quotation
        duplicate.insert(ignore_permissions=True)
        linked_urls.add(row.file_url)
        copied += 1
    return {"linked": copied}


DECORATION_WORDS = ("logo", "facebook", "linkedin", "instagram", "youtube", "twitter", "whatsapp", "wechat",
                    "signature", "banner", "icon", "image0", "imagetools", "outlook-")


def _is_email_decoration(row):
    """Signature logos and social icons are not part of a supplier's offer."""
    name = (row.get("file_name") or row.get("file_url") or "").lower()
    if not name.endswith((".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")):
        return False
    return (row.get("file_size") or 0) < 60000 or any(w in name for w in DECORATION_WORDS)


@frappe.whitelist()
def possible_replies(rfq):
    """Unlinked supplier-sender email candidates; never auto-assign by address alone."""
    doc = safe_scope("Request for Quotation", rfq)
    owners = {}
    for row in doc.suppliers:
        for email in addr_list(row.email_id):
            owners.setdefault(email, set()).add(row.supplier)
    email_to_supplier = {email: next(iter(names)) for email, names in owners.items() if len(names) == 1}
    if not email_to_supplier:
        return []
    from frappe.utils import add_days, now_datetime
    recent = frappe.get_list("Communication", filters={"sender": ["in", list(email_to_supplier)],
        "sent_or_received": "Received", "creation": [">=", add_days(now_datetime(), -90)]},
        fields=["name", "sender", "subject", "content", "communication_date", "email_account", "company"],
        order_by="creation desc", limit_page_length=100)
    known = set(frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": "Request for Quotation",
        "scope_name": rfq}, pluck="communication", limit_page_length=0))
    # Emails already filed under another RFQ or Opportunity are not possible
    # replies to this one, and neither are emails naming a different RFQ.
    ids = [r.name for r in recent if r.name not in known]
    elsewhere = set(frappe.get_all("IPSOL Conversation Link", filters={"communication": ["in", ids],
        "state": "Included"}, pluck="communication", limit_page_length=0)) if ids else set()
    ours = set(rfq_reference_variants(doc.name, doc.get("custom_internal_rfq_no")))

    def names_other_rfq(subject):
        found = set(re.findall(r"RFQ-\d{4}-\d+", subject or "", re.I))
        found.update(re.findall(r"(?<![0-9])4500\d{3,}(?![0-9])", subject or ""))
        return bool(found) and not any(reference_present(subject or "", ref) for ref in ours)

    # Owner's rule: an email is a possible reply only if it names this RFQ,
    # by its full ID (RFQ-2026-4500020) or its number (4500020).
    from frappe.utils import strip_html

    def names_this_rfq(r):
        text = (r.subject or "") + " " + strip_html(r.content or "")[:20000]
        return any(reference_present(text, ref) for ref in ours)

    return [{"name": r.name, "sender": r.sender, "subject": r.subject,
             "supplier": email_to_supplier.get(str(r.sender or "").lower()),
             "communication_date": r.communication_date}
            for r in recent if r.name not in known and r.name not in elsewhere
            and not names_other_rfq(r.subject) and names_this_rfq(r)
            and same_company_group(doc.company, email_company(r))]
