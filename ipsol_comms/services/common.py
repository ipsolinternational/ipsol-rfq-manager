"""Common access control, reference matching and email identities."""

import hashlib
import re
from email.utils import getaddresses

from ipsol_comms.services.reference_rules import reference_present

import frappe

from ipsol_comms.services.sender_policy import required_rfq_sender

INTERNAL_DOMAINS = ("ipsol-intl.com", "ngt-fzco.ae")


def addr_list(value):
    if isinstance(value, list):
        value = ",".join(value)
    # Outlook exports may use semicolons between mailbox addresses.
    value = re.sub(r'"(?:\\.|[^"\\])*"|;', lambda m: "," if m[0] == ";" else m[0], str(value or ""))
    return list(dict.fromkeys(email.strip().lower() for _, email in getaddresses([value]) if email))


def is_internal(email):
    address = addr_list(email)
    return bool(address) and all(e.rsplit("@", 1)[-1] in INTERNAL_DOMAINS for e in address)


def key_for(*parts):
    return hashlib.sha256("\0".join(str(p or "") for p in parts).encode()).hexdigest()[:40]


def token_match(text, token):
    token = (token or "").strip()
    return reference_present(text, token)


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
        result = frappe.db.get_value(comm.reference_doctype, comm.reference_name, "company")
        if result:
            return result
    # Some intake mail retains only an Opportunity timeline link. Require a
    # single company across those recorded links before using that evidence.
    opportunities = [r.link_name for r in comm.get("timeline_links") or []
                     if r.link_doctype == "Opportunity" and r.link_name]
    if opportunities:
        companies = set(frappe.get_all("Opportunity", filters={"name": ["in", opportunities]},
                                       pluck="company", limit_page_length=0))
        if len(companies) == 1:
            return companies.pop()
    # Legacy Communications may predate the Email Account.company field. Resolve
    # only through a UNIQUE configured company mailbox actually participating in
    # this message; never guess solely from a text reference or external domain.
    addresses = set(addr_list(comm.get("sender")) + addr_list(comm.get("recipients"))
                    + addr_list(comm.get("cc")))
    if not addresses:
        return None
    accounts = frappe.get_all("Email Account", filters={"company": ["is", "set"]},
        fields=["email_id", "company"], limit_page_length=200)
    companies = {row.company for row in accounts
                 if row.email_id and row.email_id.strip().lower() in addresses}
    return next(iter(companies)) if len(companies) == 1 else None


def required_company_rfq_sender(company):
    """Get required RFQ sender, if configured for IPSOL/NIKEON company."""
    if not company:
        return None
    abbreviation = frappe.db.get_value("Company", company, "abbr")
    return required_rfq_sender(company, abbreviation)


# Retained for callers from the initial staging version.
def nikeon_rfq_sender(company):
    return required_company_rfq_sender(company)


def default_rfq_account(company):
    """Resolve the mandatory procurement Email Account without fallback."""
    email = required_company_rfq_sender(company)
    if not email:
        return None
    row = resolve_sender(company, email)
    return row.name
