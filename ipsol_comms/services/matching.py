"""Incremental, company-scoped Opportunity/RFQ email association.

Incoming communications are matched as they arrive. A paginated background
backfill finds older subject/body references and Message-ID reply chains when a
user opens an Opportunity or RFQ; the browser never scans email bodies.

A reference alone is NOT sufficient to attribute an email to a particular
supplier where multiple suppliers are involved. Ambiguity is kept for review.
"""

import re

import frappe
from frappe.utils import now_datetime, strip_html

from ipsol_comms.services.common import addr_list, email_company, is_internal, key_for, related_companies, unique_messages
from ipsol_comms.services.reference_rules import (
    extract_reference_tokens, forwarded_original_sender, reference_present,
    rfq_reference_variants, supplier_by_identity, supplier_by_unique_domain,
)

# Only read email bodies on the server during matching/backfill, not to render
# hundreds of tiles. Per-worker lookup is bounded; no full-table browser scans.
PAGE_SIZE = 180
INTERNAL_REFERENCE_TYPES = ("Opportunity", "Request for Quotation")


def _internal_message(comm):
    sender_is_internal = is_internal(comm.get("sender"))
    to_cc = addr_list(comm.get("recipients")) + addr_list(comm.get("cc")) + addr_list(comm.get("bcc"))
    return sender_is_internal and (all(is_internal(x) for x in to_cc) if to_cc else
        comm.get("sent_or_received") == "Received" and _crm_mailbox(comm))


def internal_opportunity_companies(comm, mailbox_company):
    """Limit shared routing to companies mapped to the participating team domains."""
    companies = {mailbox_company} if mailbox_company else set()
    addresses = addr_list(comm.get("sender")) + addr_list(comm.get("recipients")) + addr_list(comm.get("cc"))
    domains = {address.rsplit("@", 1)[-1] for address in addresses}
    if len(domains) != 2 or not _internal_message(comm):
        return companies
    mapped = frappe.get_all("Email Account", filters={"company": ["is", "set"]},
                            fields=["email_id", "company"], limit_page_length=0)
    domain_companies = set()
    for domain in domains:
        owners = {row.company for row in mapped
                  if (row.email_id or "").strip().lower().endswith("@" + domain)}
        if len(owners) == 1:
            domain_companies.update(owners)
    if mailbox_company in domain_companies:
        companies.update(domain_companies)
    return companies


def _internal_opportunities(companies, hay, subject):
    # SQL narrows the rows before the boundary check, including multi-word
    # customer references which cannot be recovered by splitting into tokens.
    rows = frappe.db.sql("""
        SELECT name, custom_customer_rfq_number FROM `tabOpportunity`
        WHERE company IN %(companies)s AND LENGTH(TRIM(custom_customer_rfq_number)) >= 3
          AND LOCATE(LOWER(TRIM(custom_customer_rfq_number)), LOWER(%(text)s)) > 0
    """, {"companies": tuple(companies), "text": hay}, as_dict=True)
    return [(r.name, reference_present(subject, r.custom_customer_rfq_number)) for r in rows
            if reference_present(hay, r.custom_customer_rfq_number)]


def ensure_link(communication, scope_doctype, scope_name, company, supplier=None,
                reason="", state="Included", internal=False, received=True):
    """Idempotent: preserve manual exclusions; upgrade genuine new evidence."""
    # A manual unlink is document-scoped, not merely supplier-scoped. Without
    # this tombstone another automatic supplier identity can resurrect the
    # same message on the next background match. An explicit restoration can
    # add an Included link again; automatic processing cannot.
    exclusion = frappe.db.exists("IPSOL Conversation Link", {
        "communication": communication, "scope_doctype": scope_doctype,
        "scope_name": scope_name, "state": "Excluded", "supplier": ["is", "not set"],
        "match_reason": ["like", "Manual Unlink:%"],
    })
    included = frappe.db.exists("IPSOL Conversation Link", {
        "communication": communication, "scope_doctype": scope_doctype,
        "scope_name": scope_name, "state": "Included", "supplier": supplier,
    })
    if exclusion and not included and state != "Excluded":
        return frappe.get_doc("IPSOL Conversation Link", exclusion)
    key = key_for(communication, scope_doctype, scope_name, supplier or "-")
    existing = frappe.db.exists("IPSOL Conversation Link", key)
    if existing:
        doc = frappe.get_doc("IPSOL Conversation Link", existing)
        if doc.state == "Review" and state == "Included":
            doc.db_set({"state": "Included", "match_reason": reason,
                        "is_internal": int(internal),
                        "action_status": "Needs Reply" if received and not internal else "No Action"},
                       update_modified=False)
        if doc.state == "Included" and internal and not doc.is_internal:
            doc.db_set({"is_internal": 1, "action_status": "No Action"}, update_modified=False)
        if (doc.state == "Included" and internal and
                "forwarded customer inquiry" in reason and
                "forwarded customer inquiry" not in (doc.match_reason or "")):
            doc.db_set({"match_reason": reason, "is_internal": 1}, update_modified=False)
        # "Excluded" is an explicit user decision and cannot be re-included
        # by background scans. Existing Included associations also stay linked.
        return doc
    if scope_doctype == "Request for Quotation" and supplier and state == "Included":
        competing = frappe.get_all("IPSOL Conversation Link", filters={
            "scope_doctype": scope_doctype, "scope_name": scope_name,
            "communication": communication, "state": "Included"},
            fields=["supplier"], limit_page_length=20)
        if any(x.supplier and x.supplier != supplier for x in competing):
            state, reason = "Review", "Conflicting supplier identities; review required"
    row = frappe.get_doc({
        "doctype": "IPSOL Conversation Link", "unique_key": key,
        "communication": communication, "scope_doctype": scope_doctype,
        "scope_name": scope_name, "company": company, "supplier": supplier,
        "state": state, "match_reason": reason,
        "is_internal": int(internal),
        "action_status": "Needs Reply" if received and not internal and state == "Included" else "No Action",
    })
    try:
        row.insert(ignore_permissions=True)
    except frappe.DuplicateEntryError:
        # Two workers (the new-email job and the 5-minute safety net) can match
        # the same email at the same moment. The other worker's link is the
        # same association, so reuse it instead of failing the whole match.
        return frappe.get_doc("IPSOL Conversation Link", key)
    return row


def _parent_communications(comm):
    """Communications this email replies to (by Message-ID or ERPNext link)."""
    msg_id = str(comm.get("in_reply_to") or "").strip().strip("<>")
    if not msg_id:
        return []
    parents = frappe.get_all("Communication", filters={"message_id": ["in", [msg_id, "<" + msg_id + ">"]]},
                             pluck="name", limit_page_length=10)
    if frappe.db.exists("Communication", msg_id):
        parents.append(msg_id)
    return list(dict.fromkeys(parents))


def _linked_parents(comm):
    parents = _parent_communications(comm)
    if not parents:
        return []
    return frappe.get_all("IPSOL Conversation Link", filters={
        "communication": ["in", list(set(parents))], "state": "Included"},
        fields=["scope_doctype", "scope_name", "supplier", "company"], limit_page_length=100)


def _supplier_addresses(rfq):
    identity = {row.supplier: set(addr_list(row.email_id))
                for row in rfq.suppliers if row.supplier}
    names = list(identity)
    if names:
        master = frappe.get_all("Supplier", filters={"name": ["in", names]},
                                fields=["name", "email_id", "supplier_primary_contact"],
                                limit_page_length=0)
        contacts = {x.supplier_primary_contact for x in master if x.supplier_primary_contact}
        contact_emails = {}
        if contacts:
            contact_emails = {r.name: r.email_id for r in frappe.get_all(
                "Contact", filters={"name": ["in", list(contacts)]},
                fields=["name", "email_id"], limit_page_length=0)}
        for row in master:
            identity[row.name].update(addr_list(row.email_id))
            identity[row.name].update(addr_list(contact_emails.get(row.supplier_primary_contact)))
    return identity


def _identify_supplier(rfq, comm, forwarded=None):
    if comm.get("custom_rfq_supplier") in {row.supplier for row in rfq.suppliers}:
        return comm.custom_rfq_supplier, False
    identity = _supplier_addresses(rfq)
    addresses = addr_list(comm.get("sender")) + addr_list(comm.get("recipients")) + addr_list(comm.get("cc"))
    supplier, ambiguous = supplier_by_identity(addresses, identity, forwarded)
    if supplier or ambiguous:
        return supplier, ambiguous
    # A reply from sales2@example-valves.com can belong to the supplier whose
    # RFQ recipient was sales@example-valves.com, but never infer from Gmail,
    # QQ, Outlook or a domain shared by multiple RFQ suppliers.
    if comm.get("sent_or_received") == "Received" and not is_internal(comm.get("sender")):
        return supplier_by_unique_domain(addr_list(comm.get("sender"))[0] if addr_list(comm.get("sender")) else "",
                                         identity), False
    return None, False


def _reference_candidates(company, comm, hay, subject, opportunity_ref=None, include_opportunities=True):
    """Find indexed company/number candidates, then verify exact boundaries."""
    priority = re.findall(r"(?<![a-z0-9])(?:rfq-\d{4}-)?4500\d+(?![a-z0-9])", hay, re.I)
    # Customer identifiers can occur late in a quoted RFQ or specification.
    numbered = re.findall(r"(?<![A-Za-z0-9])(?=[A-Za-z0-9._/-]*[0-9])[A-Za-z0-9][A-Za-z0-9._/-]{2,95}", hay)
    tokens = list(dict.fromkeys(priority + ([opportunity_ref] if opportunity_ref else [])
                                + extract_reference_tokens(subject, 150)
                                + re.findall(r"(?<![A-Za-z0-9])\d{3,}(?![A-Za-z0-9])", hay)
                                + [value.rstrip(".,;") for value in numbered]))
    tokens += [x for x in extract_reference_tokens(hay, 800) if x not in tokens]

    result = {"Opportunity": [], "Request for Quotation": []}
    if not tokens:
        return result
    companies = ["in", sorted(related_companies(company))]
    # Candidate RFQs by entire name, saved internal number, or numeric final
    # component of ERPNext's named RFQ (e.g. RFQ-2026-4500010 -> 4500010).
    rfq_map = {}
    for field in ("name", "custom_internal_rfq_no"):
        for start in range(0, len(tokens), 100):
            rows = frappe.get_all("Request for Quotation", filters={
                "company": companies, field: ["in", tokens[start:start+100]]},
                fields=["name", "custom_internal_rfq_no"], limit_page_length=100)
            for row in rows:
                rfq_map[row.name] = row
    digits = list(dict.fromkeys(x for x in tokens if re.fullmatch(r"4500\d+", x)))
    for ref in digits:
        rows = frappe.get_all("Request for Quotation", filters={
            "company": companies, "name": ["like", "%" + ref]},
            fields=["name", "custom_internal_rfq_no"], limit_page_length=0)
        for row in rows:
            rfq_map[row.name] = row
    for row in rfq_map.values():
        refs = rfq_reference_variants(row.name, row.custom_internal_rfq_no)
        if any(reference_present(hay, ref) for ref in refs):
            result["Request for Quotation"].append((row.name,
                any(reference_present(subject, ref) for ref in refs)))

    if include_opportunities and comm.get("reference_doctype") != "Request for Quotation":
        opp_map = {}
        for start in range(0, len(tokens), 100):
            rows = frappe.get_all("Opportunity", filters={"company": companies,
                "custom_customer_rfq_number": ["in", tokens[start:start+100]]},
                fields=["name", "custom_customer_rfq_number", "contact_email"],
                limit_page_length=100)
            for row in rows:
                opp_map[row.name] = row
        # Some customer references contain spaces (e.g. "RFQ 2026-001").
        # Only CRM-addressed correspondence needs this bounded fallback; RFQ
        # bulk sends must not scan the Opportunity master 500 times.
        if not opp_map and _crm_mailbox(comm):
            other = frappe.get_all("Opportunity", filters={"company": companies,
                "custom_customer_rfq_number": ["is", "set"]},
                fields=["name", "custom_customer_rfq_number", "contact_email"],
                limit_page_length=1500)
            for row in other:
                if reference_present(hay, row.custom_customer_rfq_number):
                    opp_map[row.name] = row
        for row in opp_map.values():
            if reference_present(hay, row.custom_customer_rfq_number):
                result["Opportunity"].append((row.name,
                    reference_present(subject, row.custom_customer_rfq_number)))
    return result


def _crm_mailbox(comm):
    addresses = set(addr_list(comm.get("recipients")) + addr_list(comm.get("cc")) + addr_list(comm.get("bcc")))
    if comm.get("email_account"):
        address = frappe.db.get_value("Email Account", comm.email_account, "email_id")
        addresses.update(addr_list(address))
    return any(a in ("crm@ipsol-intl.com", "crm@ngt-fzco.ae") for a in addresses)


OPPORTUNITY_ID = re.compile(r"(?<![A-Za-z0-9])CRM-OPP-\d{4}-\d{3,6}(?![A-Za-z0-9])", re.I)
QUOTATION_ID = re.compile(r"(?<![A-Za-z0-9])SAL-QTN-\d{4}-\d{3,6}(?![A-Za-z0-9])", re.I)
REPLY_PREFIX = re.compile(r"^\s*((re|fw|fwd|aw|wg|tr|sv|vs)\s*(\[\d+\])?\s*:\s*)+", re.I)


def opportunities_by_number(subject, body):
    """Opportunities named in the email by Opportunity or Quotation number.

    The subject wins: our own outgoing subjects carry "[CRM-OPP-…]", while a
    body can quote older, unrelated emails. Returns (names, found_in_subject).
    """
    for text, in_subject in ((subject or "", True), (body or "", False)):
        opportunities = {m.upper() for m in OPPORTUNITY_ID.findall(text)}
        quotations = {m.upper() for m in QUOTATION_ID.findall(text)}
        names = set()
        if opportunities:
            names.update(frappe.get_all("Opportunity", filters={"name": ["in", sorted(opportunities)]},
                                        pluck="name", limit_page_length=20))
        if quotations:
            names.update(frappe.get_all("Quotation", filters={"name": ["in", sorted(quotations)],
                "opportunity": ["is", "set"]}, pluck="opportunity", limit_page_length=20))
        if names:
            return sorted(names), in_subject
    return [], False


def is_supplier_mail(comm):
    """True when an outside party on the email is one of our suppliers."""
    outside = [a for a in addr_list(comm.get("sender")) + addr_list(comm.get("recipients"))
               + addr_list(comm.get("cc")) if not is_internal(a)]
    if not outside:
        return False
    return bool(frappe.get_all("Supplier", filters={"email_id": ["in", outside]}, limit_page_length=1)
                or frappe.get_all("Request for Quotation Supplier", filters={"email_id": ["in", outside]},
                                  limit_page_length=1))


def normalized_subject(subject):
    """Subject without Re:/Fwd: prefixes, our [CRM-OPP-…] tag and extra spaces."""
    text = REPLY_PREFIX.sub("", subject or "")
    text = re.sub(r"\[\s*CRM-OPP-\d{4}-\d{3,6}\s*\]", " ", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip().lower()


def same_subject_opportunity(comm, company):
    """Last resort for customers whose email program drops reply headers.

    Links only when one Opportunity already holds an email with the same
    subject AND at least one outside person on this email took part in it.
    """
    core = normalized_subject(comm.get("subject"))
    if len(core) < 15:
        return None
    people = {a for a in addr_list(comm.get("sender")) + addr_list(comm.get("recipients"))
              + addr_list(comm.get("cc")) if not is_internal(a)}
    if not people:
        return None
    similar = frappe.get_all("Communication", filters={"communication_medium": "Email",
        "name": ["!=", comm.name], "subject": ["like", "%" + core[:120] + "%"]},
        fields=["name", "subject", "sender", "recipients", "cc"], order_by="creation desc",
        limit_page_length=50)
    similar = [x for x in similar if normalized_subject(x.subject) == core
               and people & set(addr_list(x.sender) + addr_list(x.recipients) + addr_list(x.cc))]
    if not similar:
        return None
    owners = set(frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": "Opportunity",
        "state": "Included", "company": ["in", sorted(related_companies(company))],
        "communication": ["in", [x.name for x in similar]]},
        pluck="scope_name", limit_page_length=50))
    return owners.pop() if len(owners) == 1 else None


def process_communication(communication, recount_scopes=None, opportunity_ref=None):
    if not frappe.db.exists("Communication", communication):
        return
    comm = frappe.get_doc("Communication", communication)
    if comm.communication_medium != "Email":
        mark_processed(comm.name)
        return
    company = email_company(comm)
    timeline_opps = [r.link_name for r in comm.get("timeline_links") or []
                     if r.link_doctype == "Opportunity" and r.link_name]
    if not company:
        # Only an authenticated, company-mapped mailbox or an existing company
        # document reference is acceptable. No guessed cross-company links.
        mark_processed(comm.name)
        return
    internal = _internal_message(comm)
    group = related_companies(company)
    opportunity_companies = (internal_opportunity_companies(comm, company) if internal else {company}) | group
    plain = strip_html(comm.content or "")
    subject = comm.subject or ""
    hay = subject + " " + plain
    forwarded = forwarded_original_sender(plain, subject) if internal else None
    if forwarded and is_internal(forwarded):
        forwarded = None
    # Only a customer's or supplier's own email can need a reply; a copy of
    # our sales team's email arriving in another mailbox cannot.
    received = comm.sent_or_received == "Received" and not is_internal(comm.sender)
    targets = {}
    target_companies = {}

    def add(dt, name, supplier=None, why="", review=False):
        if dt not in INTERNAL_REFERENCE_TYPES or not name:
            return
        owner = frappe.db.get_value(dt, name, "company")
        if not owner or owner not in (opportunity_companies if dt == "Opportunity" else group):
            return
        if dt == "Request for Quotation" and supplier:
            if not frappe.db.exists("Request for Quotation Supplier", {
                "parent": name, "parenttype": dt, "supplier": supplier}):
                return
        target_companies[(dt, name)] = owner
        key = (dt, name, supplier)
        # Higher confidence (Included) takes priority over Review.
        old = targets.get(key)
        if old is None or (old[1] and not review):
            targets[key] = (why, review)

    native = comm.get("reference_doctype")
    if native in INTERNAL_REFERENCE_TYPES:
        if native == "Opportunity":
            add(native, comm.reference_name, why="native Opportunity link")
        else:
            rfq = frappe.get_doc(native, comm.reference_name)
            supplier, ambiguous = _identify_supplier(rfq, comm, forwarded)
            if internal:
                supplier, ambiguous = None, False
            add(native, rfq.name, supplier,
                "native RFQ link + supplier identity" if supplier else "native RFQ reference",
                review=ambiguous or (not supplier and not internal))
    for opportunity in timeline_opps:
        add("Opportunity", opportunity, why="Opportunity timeline link")
    if comm.get("custom_deal_opportunity"):
        add("Opportunity", comm.custom_deal_opportunity, why="existing Opportunity field")

    parents = [r for r in _linked_parents(comm) if r.company in group or
               (r.scope_doctype == "Opportunity" and r.company in opportunity_companies)]
    for link in parents:
        add(link.scope_doctype, link.scope_name,
            None if internal and link.scope_doctype == "Request for Quotation" else link.supplier,
            "In-Reply-To thread")

    # 2) Opportunity or Quotation number written in the email. Supplier
    # correspondence that mentions our numbers stays with the supplier RFQ.
    supplier_side = native in ("Request for Quotation", "Supplier Quotation", "Purchase Order",
                               "Purchase Receipt") or is_supplier_mail(comm)
    if not supplier_side and not any(dt == "Opportunity" for dt, _, _ in targets):
        numbered, in_subject = opportunities_by_number(subject, plain)
        for opportunity in numbered:
            add("Opportunity", opportunity,
                why="Opportunity number in email " + ("subject" if in_subject else "body"),
                review=len(numbered) != 1)

    # Native first-message forwards carry the original customer enquiry in their
    # body. Their real sender stays Internal; customer view labels the forwarded
    # original without pretending that an employee is the customer.
    # Strong native and thread links must not leak a quoted unrelated reference
    # into a second document merely because its text is in the quoted history.
    strong_opp = any(dt == "Opportunity" for dt, _, _ in targets)
    strong_rfq = any(dt == "Request for Quotation" for dt, _, _ in targets)
    candidates = ({"Opportunity": [], "Request for Quotation": []} if strong_opp or strong_rfq
                  else _reference_candidates(company, comm, hay, subject, opportunity_ref, include_opportunities=not internal))
    customer_source = native not in ("Request for Quotation", "Supplier Quotation", "Purchase Order", "Purchase Receipt")
    crm_mailbox = _crm_mailbox(comm)
    rfq_rows = candidates["Request for Quotation"]
    preferred_rfqs = [x for x in rfq_rows if x[1]] or rfq_rows
    rfq_identities = []
    if not strong_opp and not strong_rfq:
        for rfq_name, in_subject in preferred_rfqs:
            rfq = frappe.get_doc("Request for Quotation", rfq_name)
            supplier, ambiguous = _identify_supplier(rfq, comm, forwarded)
            if internal:
                supplier, ambiguous = None, False
            rfq_identities.append((rfq_name, supplier, ambiguous, in_subject))
    known_supplier = any(supplier for _, supplier, _, _ in rfq_identities)
    procurement_mail = any(a in {"proc@ngt-fzco.ae", "proc@ipsol-intl.com"}
                           for a in addr_list(comm.sender) + addr_list(comm.recipients) + addr_list(comm.cc))
    subject_is_supplier_rfq = any(supplier and in_subject for _, supplier, _, in_subject in rfq_identities)
    if internal and not strong_opp:
        rows = _internal_opportunities(opportunity_companies, hay, subject)
        candidates["Opportunity"] = rows
        preferred = [row for row in rows if row[1]] or rows
        for opp_name, _ in preferred:
            add("Opportunity", opp_name, why="internal email with exact customer RFQ reference",
                review=len(preferred) != 1)
    elif customer_source and not strong_opp and not strong_rfq:
        rows = candidates["Opportunity"]
        preferred = [x for x in rows if x[1]] or rows
        for opp_name, in_subject in preferred:
            opportunity = frappe.get_doc("Opportunity", opp_name)
            known_addresses = {a for a in addr_list(opportunity.get("contact_email")) if not is_internal(a)}
            observed_addresses = {a for a in addr_list(comm.get("sender")) +
                                  addr_list(comm.get("recipients")) + addr_list(comm.get("cc"))
                                  if not is_internal(a)}
            if forwarded:
                observed_addresses.add(forwarded)
            contact_matches = bool(known_addresses & observed_addresses)
            # Supplier quotes often embed the original customer's RFQ number.
            # Never show those as customer replies just because text matches.
            if known_supplier and (subject_is_supplier_rfq or not crm_mailbox):
                continue
            unique_ref = len(preferred) == 1
            trusted_customer_mail = (internal or crm_mailbox or contact_matches or
                                     (unique_ref and not known_supplier and not procurement_mail)) and not subject_is_supplier_rfq
            add("Opportunity", opp_name,
                why="exact customer RFQ reference" + ("; forwarded customer inquiry" if forwarded else ""),
                review=not unique_ref or not trusted_customer_mail)

    if not strong_opp and not strong_rfq:
        for name, supplier, ambiguous, in_subject in rfq_identities:
            # Customer inquiries arriving at CRM should not be assigned to an
            # RFQ merely because they contain a supplier RFQ-looking token.
            if crm_mailbox and candidates["Opportunity"] and not supplier:
                continue
            add("Request for Quotation", name, supplier,
                "exact RFQ subject/body and supplier/thread" if supplier else "exact RFQ reference; supplier review",
                review=len(preferred_rfqs) > 1 or ambiguous or (not supplier and not internal))

    for (dt, name, supplier), (why, review) in targets.items():
        if dt == "Opportunity" and internal and forwarded:
            why += "; forwarded customer inquiry"
        link = ensure_link(comm.name, dt, name, target_companies[(dt, name)], supplier, why,
                           "Review" if review else "Included", internal, received)
        # Old generic review links should no longer show as unresolved after a
        # uniquely identified supplier is included.
        if dt == "Request for Quotation" and supplier and link.state == "Included":
            pending = frappe.get_all("IPSOL Conversation Link", filters={
                "scope_doctype": dt, "scope_name": name,
                "communication": comm.name, "state": "Review", "supplier": ["is", "not set"]},
                fields=["name"], limit_page_length=10)
            for row in pending:
                frappe.db.set_value("IPSOL Conversation Link", row.name, "state", "Excluded")
    # Our own reply in the thread (also when sent from Outlook) answers the
    # email it replies to, so that email no longer "Needs reply".
    if is_internal(comm.sender) and comm.get("in_reply_to") and not internal:
        parents = _parent_communications(comm)
        if parents:
            for row in frappe.get_all("IPSOL Conversation Link", filters={
                    "communication": ["in", parents], "action_status": "Needs Reply"},
                    pluck="name", limit_page_length=0):
                frappe.db.set_value("IPSOL Conversation Link", row, "action_status", "Replied",
                                    update_modified=False)

    # 4) Same subject and same outside people as an email already linked.
    if (not targets and received and not internal and native not in (
            "Request for Quotation", "Supplier Quotation", "Purchase Order", "Purchase Receipt")
            and not is_supplier_mail(comm)):
        opportunity = same_subject_opportunity(comm, company)
        if opportunity:
            add("Opportunity", opportunity, why="same subject and participants as a linked email")
            for (dt, name, supplier), (why, review) in targets.items():
                ensure_link(comm.name, dt, name, target_companies[(dt, name)], supplier, why,
                            "Review" if review else "Included", internal, received)

    mark_processed(comm.name)
    scopes = {(dt, name) for dt, name, supplier in targets}
    if recount_scopes is not None:
        recount_scopes.update(scopes)
    else:
        for dt, name in scopes:
            recount(dt, name)


def _enqueue_document(doctype, name, index=0, offset=0):
    frappe.enqueue("ipsol_comms.services.matching.backfill_document", queue="long",
        doctype=doctype, name=name, task_index=index, offset=offset,
        enqueue_after_commit=True, deduplicate=True,
        job_id=key_for("ipsol-backfill", doctype, name, index, offset))


@frappe.whitelist()
def request_backfill(doctype, name):
    from ipsol_comms.services.common import safe_scope
    safe_scope(doctype, name)
    cache_key = key_for("ipsol-backfill-window", doctype, name)
    cache = frappe.cache()
    if cache.get_value(cache_key):
        return {"queued": False, "reason": "already scheduled recently"}
    cache.set_value(cache_key, 1, expires_in_sec=300)
    _enqueue_document(doctype, name)
    return {"queued": True}


def _backfill_tasks(doc):
    tasks = [("reference", doc.name)]
    if doc.doctype == "Opportunity":
        tasks.append(("custom_deal_opportunity", doc.name))
        tasks.append(("timeline", doc.name))
    values = ([doc.get("custom_customer_rfq_number")]
              if doc.doctype == "Opportunity" else
              rfq_reference_variants(doc.name, doc.get("custom_internal_rfq_no")))
    for val in values:
        if val and len(val.strip()) >= 3:
            for field in ("subject", "content"):
                tasks.append((field, val.strip()))
    # Avoid duplicate queries, keep native references before text searches.
    return list(dict.fromkeys(tasks))


def _expand_thread_chains(doctype, name, max_rounds=15):
    """Find historical replies whose subject no longer contains the RFQ ref."""
    visited = set()
    for _ in range(max_rounds):
        links = frappe.get_all("IPSOL Conversation Link", filters={
            "scope_doctype": doctype, "scope_name": name, "state": "Included"},
            pluck="communication", limit_page_length=0)
        pending = list(set(links) - visited)
        if not pending:
            return
        visited.update(pending)
        ids = set(pending)
        for offset in range(0, len(pending), 150):
            rows = frappe.get_all("Communication", filters={"name": ["in", pending[offset:offset+150]]},
                                  fields=["name", "message_id"], limit_page_length=200)
            ids.update(str(x.message_id).strip().strip("<>") for x in rows if x.message_id)
        children = []
        refs = list(ids)
        refs = list(dict.fromkeys(refs + ["<" + x + ">" for x in refs if "@" in x]))
        for offset in range(0, len(refs), 150):
            children.extend(frappe.get_all("Communication", filters={
                "communication_medium": "Email", "in_reply_to": ["in", refs[offset:offset+150]]},
                pluck="name", limit_page_length=2000))
        for child in set(children) - set(links):
            process_communication(child)


def backfill_document(doctype, name, task_index=0, offset=0):
    """Resume an indexed reference scan across background jobs without UI stalls."""
    if doctype not in INTERNAL_REFERENCE_TYPES or not frappe.db.exists(doctype, name):
        return
    doc = frappe.get_doc(doctype, name)
    tasks = _backfill_tasks(doc)
    index, start = int(task_index), int(offset)
    matched = 0
    while index < len(tasks):
        field, ref = tasks[index]
        if field == "timeline":
            names = frappe.get_all("Communication Link", filters={"link_doctype": doctype,
                "link_name": ref, "parenttype": "Communication"}, pluck="parent",
                order_by="name asc", limit_start=start, limit_page_length=PAGE_SIZE)
            for communication in names:
                process_communication(communication)
            if len(names) == PAGE_SIZE:
                _enqueue_document(doctype, name, index, start + PAGE_SIZE)
                return
            index += 1
            start = 0
            continue
        if field == "custom_deal_opportunity":
            filters = {"communication_medium": "Email", field: ref}
        elif field == "reference":
            filters = {"communication_medium": "Email", "reference_doctype": doctype,
                       "reference_name": ref}
        else:
            # The cheap LIKE is a candidate search, not the final matcher:
            # process_communication verifies company, exact token and party.
            filters = {"communication_medium": "Email", field: ["like", "%" + ref + "%"]}
        batch = frappe.get_all("Communication", filters=filters, fields=["name"],
            order_by="creation asc, name asc", limit_start=start, limit_page_length=PAGE_SIZE)
        scopes = set()
        for row in batch:
            process_communication(row.name, recount_scopes=scopes,
                opportunity_ref=doc.get("custom_customer_rfq_number") if doctype == "Opportunity" else None)
        for dt, target in sorted(scopes):
            recount(dt, target)
        matched += len(batch)
        if len(batch) == PAGE_SIZE:
            _enqueue_document(doctype, name, index, start + PAGE_SIZE)
            return {"processed": matched, "continuation": True}
        else:
            index += 1
            start = 0
    _expand_thread_chains(doctype, name)
    recount(doctype, name)
    return {"processed": matched, "continuation": False}


def remember_new_opportunity(doc, method=None):
    # Email intake inserts the Opportunity and its Communication in one request.
    frappe.local.ipsol_new_opportunity = doc.name


def capture_creation_email(doc, method=None):
    if (doc.flags.in_receive and doc.communication_medium == "Email"
            and doc.sent_or_received == "Received" and doc.reference_doctype == "Opportunity"
            and doc.reference_name and doc.reference_name == getattr(frappe.local, "ipsol_new_opportunity", None)):
        frappe.db.set_value("Opportunity", doc.reference_name, "custom_ipsol_creation_email",
                            doc.name, update_modified=False)
        frappe.local.ipsol_new_opportunity = None


def on_communication_change(doc, method=None):
    if doc.get("communication_medium") == "Email":
        frappe.enqueue("ipsol_comms.services.matching.process_communication", queue="short",
                       communication=doc.name, enqueue_after_commit=True, deduplicate=True,
                       job_id="ipsol-email-match-" + doc.name)


def on_opportunity_change(doc, method=None):
    old = doc.get_doc_before_save()
    if old and old.get("custom_customer_rfq_number") == doc.get("custom_customer_rfq_number"):
        return
    if doc.get("custom_customer_rfq_number"):
        _enqueue_document("Opportunity", doc.name)


def on_rfq_change(doc, method=None):
    old = doc.get_doc_before_save()
    old_suppliers = [(x.supplier, x.email_id) for x in old.suppliers] if old else []
    current_suppliers = [(x.supplier, x.email_id) for x in doc.suppliers]
    if (not old or old.get("custom_internal_rfq_no") != doc.get("custom_internal_rfq_no")
            or old_suppliers != current_suppliers):
        _enqueue_document("Request for Quotation", doc.name)


PROCESSED_TTL = 2 * 60 * 60  # longer than the backfill_recent window


def _processed_key(communication):
    return "ipsol-comms-matched|" + str(communication)


def mark_processed(communication):
    frappe.cache().set_value(_processed_key(communication), 1, expires_in_sec=PROCESSED_TTL)


def was_processed(communication):
    return bool(frappe.cache().get_value(_processed_key(communication)))


def backfill_recent():
    """Safety net for emails whose match job was lost.

    Each email is normally matched once by its own background job. This
    5-minute task used to re-match every email from the last 30 minutes on
    every run (about six full matches per email). It now only picks up emails
    that were never matched, so normal traffic costs nothing here.
    """
    from frappe.utils import add_to_date
    recent = frappe.get_all("Communication", filters={"communication_medium": "Email",
        "creation": [">=", add_to_date(now_datetime(), minutes=-30)]},
        fields=["name"], order_by="creation desc", limit_page_length=400)
    for row in recent:
        if not was_processed(row.name):
            process_communication(row.name)


def recount(doctype, name):
    if not frappe.get_meta(doctype).has_field("custom_unread_emails"):
        return
    links = frappe.get_all("IPSOL Conversation Link", filters={
        "scope_doctype": doctype, "scope_name": name, "state": "Included"},
        fields=["communication", "is_internal", "supplier"], limit_page_length=0)
    names = list(unique_messages({x.communication for x in links if not x.is_internal}))
    legacy = "custom_customer_read" if doctype == "Opportunity" else "custom_rfq_read"
    comms = frappe.get_all("Communication", filters={"name": ["in", names],
        "sent_or_received": "Received"}, fields=["name", "sender", "communication_date", "creation", legacy],
        limit_page_length=0) if names else []
    external = [x for x in comms if not is_internal(x.sender)]
    today = str(now_datetime().date())
    latest = max((str(c.communication_date or c.creation) for c in external), default=None)
    unread = sum(not c.get(legacy) for c in external)
    values = {
        "custom_emails_today": sum(str(c.communication_date or c.creation)[:10] == today for c in external),
        "custom_unread_emails": unread,
        "custom_last_email_received": latest,
    }
    if doctype == "Request for Quotation":
        received_names = {c.name for c in external}
        associated = [x for x in links if x.supplier and x.communication in received_names]
        values.update({
            "custom_ipsol_supplier_total": frappe.db.count("Request for Quotation Supplier", {
                "parent": name, "parenttype": "Request for Quotation"}),
            "custom_ipsol_responded_suppliers": len({x.supplier for x in associated}),
            "custom_ipsol_reply_emails": len({x.communication for x in associated}),
        })
    frappe.db.set_value(doctype, name, values, update_modified=False)
    # List view uses the normal ERPNext status indicator; a separate realtime
    # signal refreshes its email/count columns when matches or read state move.
    frappe.publish_realtime("ipsol_comms_counter_update", {"doctype": doctype}, after_commit=True)


def reset_previous_day_counts():
    """Clear yesterday's cached Today value even if no new email arrives."""
    for dt in INTERNAL_REFERENCE_TYPES:
        table = frappe.qb.DocType(dt)
        (frappe.qb.update(table).set(table.custom_emails_today, 0)
            .where((table.custom_emails_today > 0)
                   & (table.custom_last_email_received < now_datetime().date()))).run()
        frappe.publish_realtime("ipsol_comms_counter_update", {"doctype": dt}, after_commit=True)
