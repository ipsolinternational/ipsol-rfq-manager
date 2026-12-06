"""Company-safe, incremental email matching. No browser-wide Communication scans.

Only one copy of a Communication exists. IPSOL Conversation Link is a scoped
association; incorrect/ambiguous matches can be reviewed or excluded.
"""

import re

import frappe
from frappe.utils import now_datetime, strip_html

from ipsol_comms.services.common import addr_list, company_of, email_company, is_internal, key_for, token_match

EMAIL_FIELDS = [
    "name", "subject", "sender", "recipients", "cc", "creation", "communication_date",
    "sent_or_received", "in_reply_to", "message_id", "reference_doctype", "reference_name",
    "email_account", "company", "custom_deal_opportunity", "custom_rfq_supplier",
]


def ensure_link(communication, scope_doctype, scope_name, company, supplier=None,
                reason="", state="Included", internal=False, received=True):
    key = key_for(communication, scope_doctype, scope_name, supplier or "-")
    if frappe.db.exists("IPSOL Conversation Link", key):
        return frappe.get_doc("IPSOL Conversation Link", key)
    row = frappe.get_doc({
        "doctype": "IPSOL Conversation Link", "unique_key": key,
        "communication": communication, "scope_doctype": scope_doctype,
        "scope_name": scope_name, "company": company, "supplier": supplier,
        "state": state, "match_reason": reason,
        "is_internal": int(internal),
        "action_status": "Needs Reply" if received and not internal and state == "Included" else "No Action",
    })
    row.insert(ignore_permissions=True)
    return row


def _eligible_company(comm, company):
    mail_company = email_company(comm)
    return bool(company and mail_company and mail_company == company)


def _linked_parent(comm):
    parent = None
    if comm.get("in_reply_to"):
        parent = frappe.db.get_value("Communication", {"message_id": comm.in_reply_to}, "name")
        if not parent and frappe.db.exists("Communication", comm.in_reply_to):
            parent = comm.in_reply_to
    if not parent:
        return []
    return frappe.get_all("IPSOL Conversation Link", filters={"communication": parent, "state": "Included"},
                          fields=["scope_doctype", "scope_name", "supplier", "company"], limit_page_length=100)


def process_communication(communication):
    if not frappe.db.exists("Communication", communication):
        return
    comm = frappe.get_doc("Communication", communication)
    if comm.communication_medium != "Email":
        return
    company = email_company(comm)
    if not company:
        # Without mailbox/company evidence, fail closed; manual linking remains available.
        return
    internal = is_internal(comm.sender) and all(is_internal(x) for x in addr_list(comm.recipients))
    targets = []

    def add(dt, name, supplier=None, why="", review=False):
        if not name or frappe.db.get_value(dt, name, "company") != company:
            return
        entry = (dt, name, supplier, why, review)
        if entry not in targets:
            targets.append(entry)

    if comm.reference_doctype in ("Opportunity", "Request for Quotation"):
        if comm.reference_doctype == "Opportunity":
            add("Opportunity", comm.reference_name, why="native Communication reference")
        else:
            # Do not infer supplier from an RFQ shared among multiple suppliers.
            add("Request for Quotation", comm.reference_name, comm.get("custom_rfq_supplier"),
                "native Communication reference", review=not bool(comm.get("custom_rfq_supplier")))
    if comm.get("custom_deal_opportunity"):
        add("Opportunity", comm.custom_deal_opportunity, why="existing Opportunity link")

    for link in _linked_parent(comm):
        if link.company == company:
            add(link.scope_doctype, link.scope_name, link.supplier, "In-Reply-To chain")

    # Extract a manageable number of exact references from subject/body.
    # Validate against company and party before accepting any free-text matches.
    hay = (comm.subject or "") + " " + strip_html(comm.content or "")[:20000]
    refs = list(dict.fromkeys(re.findall(r"(?<![A-Za-z0-9])[A-Za-z0-9][A-Za-z0-9./_-]{3,44}(?![A-Za-z0-9])", hay)))[:250]
    rfq_numbers = list(dict.fromkeys(re.findall(r"(?<!\d)\d{6,16}(?!\d)", hay)))[:50]
    if refs:
        # Only indexed exact customer-RFQ-number candidates; never scan every Opportunity.
        opp_rows = frappe.get_all("Opportunity", filters={"company": company,
            "custom_customer_rfq_number": ["in", refs]},
            fields=["name", "custom_customer_rfq_number", "contact_email"], limit_page_length=100)
        for opp in opp_rows:
            external = [a for a in addr_list(comm.sender) + addr_list(comm.recipients) if not is_internal(a)]
            known = addr_list(opp.contact_email)
            strong = bool(set(external) & set(known))
            if strong and token_match(hay, opp.custom_customer_rfq_number):
                add("Opportunity", opp.name, why="exact customer RFQ + contact email")
            elif token_match(hay, opp.custom_customer_rfq_number):
                add("Opportunity", opp.name, why="candidate customer RFQ; verify customer", review=True)
    for ref in rfq_numbers:
        r = frappe.get_all("Request for Quotation", filters={"company": company, "name": ["like", "%" + ref + "%"]},
                           fields=["name"], limit_page_length=20)
        r += frappe.get_all("Request for Quotation", filters={"company": company,
            "custom_internal_rfq_no": ref}, fields=["name"], limit_page_length=20)
        for found in {x.name for x in r}:
            rfq_doc = frappe.get_doc("Request for Quotation", found)
            addresses = set(addr_list(comm.sender) + addr_list(comm.recipients) + addr_list(comm.cc))
            suppliers = [row.supplier for row in rfq_doc.suppliers if addresses & set(addr_list(row.email_id))]
            suppliers = list(set(suppliers))
            if len(suppliers) == 1 and token_match(hay, ref):
                add("Request for Quotation", found, suppliers[0], "exact RFQ + supplier address")
            elif token_match(hay, ref):
                add("Request for Quotation", found, why="RFQ reference, supplier ambiguous", review=True)

    for dt, name, supplier, why, review in targets:
        # Auto-scope is unique per Communication; existing Excluded records never get reinstated.
        state = "Review" if review else "Included"
        ensure_link(comm.name, dt, name, company, supplier, why, state, internal,
                    received=comm.sent_or_received == "Received")
        recount(dt, name)


def on_communication_change(doc, method=None):
    if doc.get("communication_medium") != "Email":
        return
    frappe.enqueue("ipsol_comms.services.matching.process_communication", queue="short",
                   communication=doc.name, enqueue_after_commit=True, deduplicate=True,
                   job_id="ipsol-email-match-" + doc.name)


def on_opportunity_change(doc, method=None):
    if not doc.get("custom_customer_rfq_number"):
        return
    # A newly entered Customer RFQ triggers backfill once; browser need not search
    # hundreds of emails every time someone opens the Opportunity.
    old = doc.get_doc_before_save()
    if old and old.get("custom_customer_rfq_number") == doc.custom_customer_rfq_number:
        return
    frappe.enqueue("ipsol_comms.services.matching.backfill_opportunity", queue="short",
                   opportunity=doc.name, enqueue_after_commit=True)


def backfill_opportunity(opportunity):
    opp = frappe.get_doc("Opportunity", opportunity)
    ref = (opp.get("custom_customer_rfq_number") or "").strip()
    if len(ref) < 4:
        return
    for field in ("subject", "content"):
        rows = frappe.get_all("Communication", filters={"communication_medium": "Email", field: ["like", "%" + ref + "%"]},
                              fields=["name"], order_by="creation desc", limit_page_length=500)
        for row in rows:
            process_communication(row.name)


def backfill_recent():
    from frappe.utils import add_to_date
    recent = frappe.get_all("Communication", filters={"communication_medium": "Email",
        "creation": [">=", add_to_date(now_datetime(), minutes=-15)]},
        fields=["name"], order_by="creation desc", limit_page_length=250)
    for row in recent:
        process_communication(row.name)


def recount(doctype, name):
    fields = frappe.get_meta(doctype)
    if not fields.has_field("custom_unread_emails"):
        return
    links = frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": doctype,
        "scope_name": name, "state": "Included"}, fields=["communication", "is_internal"], limit_page_length=0)
    names = list({x.communication for x in links if not x.is_internal})
    if not names:
        if doctype == "Request for Quotation":
            frappe.db.set_value(doctype, name, {
                "custom_ipsol_supplier_total": frappe.db.count("Request for Quotation Supplier",
                    {"parent": name, "parenttype": doctype}),
                "custom_ipsol_responded_suppliers": 0, "custom_ipsol_reply_emails": 0,
                "custom_unread_emails": 0, "custom_emails_today": 0}, update_modified=False)
        return
    comms = frappe.get_all("Communication", filters={"name": ["in", names], "sent_or_received": "Received"},
        fields=["name", "communication_date", "creation"], limit_page_length=0)
    visible = [c for c in comms if not is_internal(frappe.db.get_value("Communication", c.name, "sender"))]
    today = now_datetime().date()
    num_today = sum(str(c.communication_date or c.creation)[:10] == str(today) for c in visible)
    latest = max((str(c.communication_date or c.creation) for c in visible), default=None)
    legacy = "custom_customer_read" if doctype == "Opportunity" else "custom_rfq_read"
    unread = sum(not frappe.db.get_value("Communication", c.name, legacy) for c in visible)
    update = {"custom_emails_today": num_today, "custom_unread_emails": unread}
    if doctype == "Request for Quotation":
        reply_links = frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": doctype,
            "scope_name": name, "state": "Included"}, fields=["communication", "supplier"], limit_page_length=0)
        received_names = {m.name for m in visible}
        reply_matches = [x for x in reply_links if x.communication in received_names and x.supplier]
        update.update({
            "custom_ipsol_supplier_total": frappe.db.count("Request for Quotation Supplier", {"parent": name, "parenttype": doctype}),
            "custom_ipsol_responded_suppliers": len({x.supplier for x in reply_matches}),
            "custom_ipsol_reply_emails": len({x.communication for x in reply_matches}),
        })
    if latest:
        update["custom_last_email_received"] = latest
    frappe.db.set_value(doctype, name, update, update_modified=False)
