"""Common access control, reference matching and email identities."""

import hashlib
import re
from email.utils import getaddresses

import frappe

INTERNAL_DOMAINS = ("ipsol-intl.com", "ngt-fzco.ae")


def addr_list(value):
    if isinstance(value, list):
        value = ",".join(value)
    return list(dict.fromkeys(email.strip().lower() for _, email in getaddresses([str(value or "")]) if email))


def is_internal(email):
    address = addr_list(email)
    return bool(address) and all(e.rsplit("@", 1)[-1] in INTERNAL_DOMAINS for e in address)


def key_for(*parts):
    return hashlib.sha256("\0".join(str(p or "") for p in parts).encode()).hexdigest()[:40]


def token_match(text, token):
    token = (token or "").strip()
    if len(token) < 4:
        return False
    return bool(re.search(r"(?<![\w])" + re.escape(token) + r"(?![\w])", text or "", flags=re.I))


def safe_scope(doctype, name, permission="read"):
    if doctype not in ("Opportunity", "Request for Quotation"):
        frappe.throw("Unsupported conversation document", frappe.PermissionError)
    doc = frappe.get_doc(doctype, name)
    doc.check_permission(permission)
    return doc


def company_of(doc):
    return doc.get("company") or None


def outgoing_accounts(company):
    if not company:
        return []
    # Access is limited to outgoing accounts explicitly mapped to this company.
    rows = frappe.get_all("Email Account", filters={"company": company, "enable_outgoing": 1},
                           fields=["name", "email_id", "signature"], limit_page_length=100)
    return [r for r in rows if r.email_id]


def resolve_sender(company, sender):
    sender = (sender or "").strip().lower()
    allowed = {r.email_id.lower(): r for r in outgoing_accounts(company)}
    if sender not in allowed:
        frappe.throw("Choose a configured outgoing Email Account belonging to this company.")
    return allowed[sender]


def email_company(comm):
    # The authenticated receiving mailbox is the preferred company evidence;
    # a manually entered Communication.company must not override it.
    if comm.get("email_account"):
        mailbox_company = frappe.db.get_value("Email Account", comm.email_account, "company")
        if mailbox_company:
            return mailbox_company
    if comm.get("company"):
        return comm.company
    if comm.get("reference_doctype") in ("Opportunity", "Request for Quotation"):
        return frappe.db.get_value(comm.reference_doctype, comm.reference_name, "company")
    return None
