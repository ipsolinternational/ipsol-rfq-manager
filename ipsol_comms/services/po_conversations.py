"""Purchase Order "Supplier Conversation": every email with the PO's supplier about this order.

An email is linked to a Purchase Order when

* it was sent from the PO (reference on the Communication),
* it is in the same thread as an email already on the PO,
* it names the PO number (or the supplier's quotation reference on the PO), or
* it comes from / goes to the supplier's address or company domain and the
  supplier has only ONE open Purchase Order (with several open orders it waits
  in "Supplier emails to review" on each of them instead of being guessed).

The supplier's earlier RFQ conversation (from the RFQ behind the PO's supplier
quotation) is brought in too, so the whole negotiation is in one place.
"""

import re

import frappe
from frappe.utils import add_days, get_datetime, now_datetime, strip_html

from ipsol_comms.services.common import addr_list, email_company, is_internal, unique_messages

SCOPE = "Purchase Order"
CLOSED = ("Closed", "Completed", "Cancelled")
GENERIC_DOMAINS = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.uk", "hotmail.com", "outlook.com",
                   "live.com", "msn.com", "icloud.com", "me.com", "aol.com", "ymail.com", "proton.me",
                   "protonmail.com", "gmx.com", "zoho.com", "yandex.com", "mail.com", "163.com", "qq.com",
                   "126.com", "rediffmail.com"}


def _domain(address):
    return address.rsplit("@", 1)[-1].lower() if "@" in address else ""


def match_keys(emails):
    """('addr', x) for every outside address, plus ('dom', d) for a company's own domain."""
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


def references_in(text, references):
    """References (PO number, supplier quote no.) found as whole tokens in the text."""
    found = []
    for ref in references:
        ref = (ref or "").strip()
        if len(ref) < 6 or not re.search(r"\d", ref):
            continue
        if re.search(r"(?<![A-Za-z0-9])" + re.escape(ref) + r"(?![A-Za-z0-9])", text or "", re.I):
            found.append(ref)
    return found


def _po_references(po):
    refs = [po.name]
    supplier_ref = (po.get("custom_supplier_reference") or "").strip()
    # "QTE067898 - Revision R02" -> "QTE067898"
    first = re.split(r"\s+[\u2013\-/]\s+|\s+", supplier_ref)[0] if supplier_ref else ""
    if first:
        refs.append(first)
    return refs


def supplier_emails(supplier, po=None):
    """Every address we know for the supplier: master, its contacts and the PO contact."""
    found = set(addr_list(frappe.db.get_value("Supplier", supplier, "email_id") or ""))
    contacts = frappe.get_all("Dynamic Link", filters={"parenttype": "Contact", "link_doctype": "Supplier",
        "link_name": supplier}, pluck="parent", limit_page_length=200)
    if contacts:
        for email in frappe.get_all("Contact Email", filters={"parenttype": "Contact", "parent": ["in", contacts]},
                                    pluck="email_id", limit_page_length=500):
            found.update(addr_list(email))
    if po is not None:
        found.update(addr_list(po.get("contact_email") or ""))
    return {x.lower() for x in found if not is_internal(x)}


def _open_pos():
    return frappe.get_all(SCOPE, filters={"docstatus": ["<", 2], "status": ["not in", CLOSED]},
        fields=["name", "supplier", "company", "creation", "transaction_date", "contact_email",
                "custom_supplier_reference"], limit_page_length=0)


def _thread_pos(comm):
    from ipsol_comms.services.matching import _parent_communications
    parents = _parent_communications(comm)
    if not parents:
        return set()
    return set(frappe.get_all("IPSOL Conversation Link", filters={
        "scope_doctype": SCOPE, "communication": ["in", parents], "state": "Included"},
        pluck="scope_name", limit_page_length=50))


def pos_for(comm, open_pos=None):
    """{po: reason} for one email. Pure on the data it is given, apart from lookups."""
    found = {}
    if comm.get("reference_doctype") == SCOPE and comm.get("reference_name"):
        found[comm.reference_name] = "sent from the purchase order"
    for po in _thread_pos(comm):
        found.setdefault(po, "same email thread")
    open_pos = _open_pos() if open_pos is None else open_pos
    if not open_pos:
        return found
    text = (comm.get("subject") or "") + " " + strip_html(comm.get("content") or "")[:20000]
    for po in open_pos:
        if references_in(text, _po_references(po)):
            found.setdefault(po.name, "PO number / supplier reference in the email")
    external = [a.lower() for a in addr_list(comm.get("sender")) + addr_list(comm.get("recipients"))
                + addr_list(comm.get("cc")) if not is_internal(a)]
    if not external:
        return found
    when = get_datetime(comm.get("communication_date") or comm.get("creation") or now_datetime())
    by_supplier = {}
    for po in open_pos:
        by_supplier.setdefault(po.supplier, []).append(po)
    keys = {("addr", a) for a in external} | {("dom", _domain(a)) for a in external
                                             if _domain(a) and _domain(a) not in GENERIC_DOMAINS}
    for supplier, pos in by_supplier.items():
        if len(pos) != 1 or pos[0].name in found:
            continue  # several open orders: never guess which one
        po = pos[0]
        if when < get_datetime(add_days(po.transaction_date or po.creation, -1)):
            continue
        if keys & match_keys(",".join(supplier_emails(supplier, po))):
            found[po.name] = "supplier's email (only open PO)"
    return found


def _link(comm, po, why):
    from ipsol_comms.services.matching import ensure_link
    doc = frappe.db.get_value(SCOPE, po, ["company", "supplier"], as_dict=True)
    if not doc:
        return False
    received = comm.sent_or_received == "Received" and not is_internal(comm.sender)
    ensure_link(comm.name, SCOPE, po, doc.company or email_company(comm), supplier=None,
                reason=why, state="Included", internal=False, received=received)
    return True


def link_communication(communication, open_pos=None):
    if not frappe.db.exists("Communication", communication):
        return []
    comm = frappe.get_doc("Communication", communication)
    if comm.communication_medium != "Email":
        return []
    return [po for po, why in pos_for(comm, open_pos).items() if _link(comm, po, why)]


def on_communication(doc, method=None):
    if doc.get("communication_medium") == "Email":
        frappe.enqueue("ipsol_comms.services.po_conversations.link_communication", queue="short",
                       communication=doc.name, enqueue_after_commit=True, deduplicate=True,
                       job_id="ipsol-po-match-" + doc.name)


def on_po_change(doc, method=None):
    if doc.docstatus < 2:
        frappe.enqueue("ipsol_comms.services.po_conversations.backfill", queue="long", po=doc.name,
                       enqueue_after_commit=True, deduplicate=True, job_id="ipsol-po-backfill-" + doc.name)


def _rfqs_for(po):
    sqs = {i.supplier_quotation for i in po.items if i.get("supplier_quotation")}
    rfqs = set()
    if sqs:
        rfqs.update(x for x in frappe.get_all("Supplier Quotation Item", filters={"parent": ["in", list(sqs)]},
                                              pluck="request_for_quotation", limit_page_length=0) if x)
    return rfqs


def backfill(po, days=365):
    """Link this PO's existing emails: RFQ history, references, thread and supplier mail."""
    doc = frappe.get_doc(SCOPE, po)
    count = 0
    # 1) The supplier's conversation on the RFQ(s) behind this order.
    for rfq in _rfqs_for(doc):
        for name in frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": "Request for Quotation",
                "scope_name": rfq, "supplier": doc.supplier, "state": "Included"},
                pluck="communication", limit_page_length=0):
            comm = frappe.get_doc("Communication", name)
            if _link(comm, po, f"earlier RFQ conversation ({rfq})"):
                count += 1
    # 2) Emails naming the PO / quote reference or with the supplier since the PO date.
    refs = _po_references(doc)
    since = add_days(doc.transaction_date or doc.creation, -1)
    patterns = ["%" + r + "%" for r in refs if len(r) >= 6]
    clauses, params = [], []
    for p in patterns:
        clauses.append("subject LIKE %s OR content LIKE %s")
        params += [p, p]
    for kind, value in match_keys(",".join(supplier_emails(doc.supplier, doc))):
        p = "%" + (value if kind == "addr" else "@" + value) + "%"
        clauses.append("sender LIKE %s OR recipients LIKE %s OR cc LIKE %s")
        params += [p, p, p]
    if clauses:
        floor = add_days(now_datetime(), -int(days))
        names = frappe.db.sql(f"""SELECT name FROM `tabCommunication`
            WHERE communication_medium = 'Email' AND creation >= %s AND creation >= %s AND ({' OR '.join(clauses)})
            ORDER BY creation DESC LIMIT 500""", [floor, since] + params, pluck=True)
        open_pos = _open_pos()
        if doc.name not in {p.name for p in open_pos}:
            open_pos.append(frappe._dict(name=doc.name, supplier=doc.supplier, company=doc.company,
                creation=doc.creation, transaction_date=doc.transaction_date, contact_email=doc.contact_email,
                custom_supplier_reference=doc.get("custom_supplier_reference")))
        for name in names:
            if po in link_communication(name, open_pos):
                count += 1
    return count


def _scope(po):
    doc = frappe.get_doc(SCOPE, po)
    doc.check_permission("read")
    return doc


@frappe.whitelist()
def summary(po):
    """Counts for the tab head, plus supplier emails that may belong here (several open POs)."""
    doc = _scope(po)
    links = frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": SCOPE, "scope_name": po,
        "state": "Included"}, fields=["communication", "action_status"], limit_page_length=0)
    ids = list(unique_messages({x.communication for x in links}))
    comms = frappe.get_all("Communication", filters={"name": ["in", ids]}, fields=["name", "sender",
        "sent_or_received", "communication_date", "creation", "has_attachment"], limit_page_length=0) if ids else []
    seen = set(frappe.get_all("IPSOL Email Seen", filters={"scope_doctype": SCOPE, "scope_name": po},
                              pluck="communication", limit_page_length=0))
    when = lambda c: str(c.communication_date or c.creation)
    replies = [c for c in comms if c.sent_or_received == "Received" and not is_internal(c.sender)]
    ours = [c for c in comms if c not in replies]
    last_reply = max((when(c) for c in replies), default="")
    last_sent = max((when(c) for c in ours), default="")
    waiting = (now_datetime() - get_datetime(last_sent)).days if last_sent and last_sent > last_reply else 0
    # Supplier emails since the PO date not on any PO (only when the supplier has several open POs).
    review = []
    open_for_supplier = frappe.db.count(SCOPE, {"supplier": doc.supplier, "docstatus": ["<", 2],
                                                 "status": ["not in", CLOSED]})
    if open_for_supplier > 1:
        keys = match_keys(",".join(supplier_emails(doc.supplier, doc)))
        clauses, params = [], []
        for kind, value in keys:
            p = "%" + (value if kind == "addr" else "@" + value) + "%"
            clauses.append("c.sender LIKE %s OR c.recipients LIKE %s OR c.cc LIKE %s")
            params += [p, p, p]
        if clauses:
            review = frappe.db.sql(f"""SELECT c.name, c.subject, c.sender, c.communication_date
                FROM `tabCommunication` c
                WHERE c.communication_medium = 'Email' AND c.creation >= %s AND ({' OR '.join(clauses)})
                  AND NOT EXISTS (SELECT 1 FROM `tabIPSOL Conversation Link` l WHERE l.communication = c.name
                                  AND l.scope_doctype = %s)
                ORDER BY c.creation DESC LIMIT 30""",
                [add_days(doc.transaction_date or doc.creation, -1)] + params + [SCOPE], as_dict=True)
    return {"supplier": doc.supplier, "supplier_name": doc.supplier_name, "company": doc.company,
            "emails": sorted(supplier_emails(doc.supplier, doc)), "total": len(comms),
            "received": len(replies), "sent": len(ours),
            "unread": sum(c.name not in seen for c in replies),
            "needs_reply": sum(x.action_status == "Needs Reply" for x in links),
            "last_reply": last_reply, "last_sent": last_sent, "waiting_days": waiting,
            "open_pos_for_supplier": open_for_supplier, "review": review,
            "rfqs": sorted(_rfqs_for(doc))}


@frappe.whitelist(methods=["POST"])
def rescan(po):
    _scope(po)
    frappe.enqueue("ipsol_comms.services.po_conversations.backfill", queue="long", po=po,
                   deduplicate=True, job_id="ipsol-po-backfill-" + po)
    return True


@frappe.whitelist()
def issuance_email(po):
    """Subject, body and PDF for 'Send PO to Supplier', from the company's issuance template."""
    from ipsol_comms.services.cases import document_pdf
    doc = _scope(po)
    if doc.docstatus != 1:
        frappe.throw("Submit the Purchase Order before sending it to the supplier.")
    nikeon = "NIKEON" in (doc.company or "").upper()
    template = ("NIKEON" if nikeon else "IPSOL") + " - Purchase Order Issuance"
    subject, body = f"Purchase Order Issuance - PO No. {doc.name} - M/s {doc.supplier_name}", ""
    if frappe.db.exists("Email Template", template):
        t = frappe.get_doc("Email Template", template)
        context = doc.as_dict()
        subject = frappe.render_template(t.subject, context)
        body = frappe.render_template(t.response_html if t.use_html else t.response, context)
    from ipsol_comms.services.common import required_company_rfq_sender
    return {"subject": subject, "body": body, "to": doc.contact_email or "",
            "sender": required_company_rfq_sender(doc.company) or "", "file": document_pdf(SCOPE, po)}
