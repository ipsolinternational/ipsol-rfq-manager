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


INTERNAL_CACHE_KEY = "ipsol-comms-internal-addresses"


def _configured_internal():
    """Extra internal domains/addresses, plus every enabled staff user's email.

    Staff sometimes write from an address outside the company domains (for
    example a personal mailbox registered as their ERPNext login). Those
    people are still our team, so their emails are internal. Cached for ten
    minutes; IPSOL Comms Settings clears the cache when saved.
    """
    cache = getattr(frappe, "cache", None)
    if cache is None:  # unit tests without Frappe
        return frozenset(), frozenset()
    cached = cache().get_value(INTERNAL_CACHE_KEY)
    if cached:
        return frozenset(cached[0]), frozenset(cached[1])
    lines = frappe.db.get_single_value("IPSOL Comms Settings", "internal_email_domains") or ""
    domains, addresses = set(), set()
    for raw in re.split(r"[\s,;]+", lines.lower()):
        item = raw.strip().lstrip("@")
        if not item:
            continue
        (addresses if "@" in item else domains).add(item)
    staff = frappe.get_all("User", filters={"enabled": 1, "user_type": "System User"},
                           pluck="email", limit_page_length=0)
    addresses.update(e.strip().lower() for e in staff if e and "@" in e)
    cache().set_value(INTERNAL_CACHE_KEY, [sorted(domains), sorted(addresses)], expires_in_sec=600)
    return frozenset(domains), frozenset(addresses)


def clear_internal_cache(*args, **kwargs):
    cache = getattr(frappe, "cache", None)
    if cache is not None:
        cache().delete_value(INTERNAL_CACHE_KEY)


def is_internal(email):
    address = addr_list(email)
    if not address:
        return False
    domains, addresses = _configured_internal()
    return all(e.rsplit("@", 1)[-1] in INTERNAL_DOMAINS or e.rsplit("@", 1)[-1] in domains
               or e in addresses for e in address)


def key_for(*parts):
    return hashlib.sha256("\0".join(str(p or "") for p in parts).encode()).hexdigest()[:40]


def token_match(text, token):
    token = (token or "").strip()
    return reference_present(text, token)


# Roles that may see margins, selling prices and customer quotations.
PRICING_ROLES = {"System Manager", "IPSOL Pricing", "Sales Manager", "Sales User", "Quotation Approver",
                 "Accounts Manager", "Accounts User"}


def can_see_pricing(user=None):
    """True when the user may see customer-side prices and profitability."""
    return bool(PRICING_ROLES & set(frappe.get_roles(user)))


def safe_scope(doctype, name, permission="read"):
    if doctype not in ("Opportunity", "Request for Quotation", "Task", "Purchase Order"):
        frappe.throw("Unsupported conversation document", frappe.PermissionError)
    doc = frappe.get_doc(doctype, name)
    doc.check_permission(permission)
    return doc


def company_of(doc):
    return doc.get("company") or None


def related_companies(company):
    """Companies whose email conversations are shared with ``company``.

    IPSOL International and Nikeon General Trading work as one group
    (Nikeon is IPSOL's international trading arm), so by default every
    company on the site shares conversations. Turning off "Share Email
    Conversations Between Companies" in IPSOL Comms Settings restores strict
    one-company-per-mailbox separation.
    """
    if not company:
        return set()
    if not hasattr(getattr(frappe, "db", None), "get_single_value"):  # unit tests without Frappe
        return {company}
    share = frappe.db.get_single_value("IPSOL Comms Settings", "share_conversations_across_companies")
    if share is None or str(share) not in ("0", "False", "false"):
        return set(frappe.get_all("Company", pluck="name", limit_page_length=0)) | {company}
    return {company}


def same_company_group(a, b):
    return bool(a) and bool(b) and (a == b or b in related_companies(a))


def outgoing_accounts(company):
    if not company:
        return []
    # Mailboxes of this company first, then those of companies sharing conversations.
    companies = related_companies(company)
    rows = frappe.get_all("Email Account", filters={"company": ["in", sorted(companies)], "enable_outgoing": 1},
                           fields=["name", "email_id", "signature", "company"], limit_page_length=100)
    rows.sort(key=lambda r: (r.company != company, (r.email_id or "").lower()))
    return [r for r in rows if r.email_id]


# Ahmad, 1-Jan-2027: customer conversations by customer country, whichever company owns the case.
#   Pakistani customer -> ahmad.ali@ipsol-intl.com if the customer wrote to Ahmad, else sales@ipsol-intl.com
#   foreign customer (UAE and every other country) -> sales@ngt-fzco.ae
CUSTOMER_DOCTYPES = ("Opportunity", "Quotation", "Sales Order", "Delivery Note", "Sales Invoice",
                     "Letter of Credit", "Project")
CUSTOMER_SENDER_PERSONAL = "ahmad.ali@ipsol-intl.com"
CUSTOMER_SENDER_DEFAULT = "sales@ipsol-intl.com"
CUSTOMER_SENDER_FOREIGN = "sales@ngt-fzco.ae"
CUSTOMER_SENDER_BLOCKED = ("sales@ngt-fzco.ae",)  # blocked for Pakistani customers only


def pick_customer_sender(received_recipients, pakistani=True):
    """Pure rule: customer country + the mailboxes the customer wrote to -> our mailbox."""
    if not pakistani:
        return CUSTOMER_SENDER_FOREIGN
    for text in received_recipients or []:
        if CUSTOMER_SENDER_PERSONAL in str(text or "").lower():
            return CUSTOMER_SENDER_PERSONAL
    return CUSTOMER_SENDER_DEFAULT


def _case_of(doctype, name):
    if doctype == "Opportunity":
        return name
    for field in ("opportunity", "custom_ipsol_opportunity", "custom_opportunity"):
        try:
            value = frappe.db.get_value(doctype, name, field)
        except Exception:
            value = None
        if value:
            return value
    return None


def customer_is_pakistani(doctype, name, case=None):
    """Customer country from its address, else its territory; unknown counts as Pakistani."""
    customer = None
    for dt, dn in ((doctype, name), ("Opportunity", case)):
        if not dn:
            continue
        meta = frappe.get_meta(dt)
        for field in ("party_name", "customer"):
            if meta.has_field(field):
                value = frappe.db.get_value(dt, dn, field)
                if value and frappe.db.exists("Customer", value):
                    customer = value
                    break
        if customer:
            break
    if not customer:
        return True
    addresses = frappe.get_all("Dynamic Link", filters={"link_doctype": "Customer", "link_name": customer,
        "parenttype": "Address"}, pluck="parent", limit_page_length=20)
    countries = [c for c in (frappe.db.get_value("Address", a, "country") for a in addresses) if c]
    if countries:
        return any(c.lower() == "pakistan" for c in countries)
    territory = (frappe.db.get_value("Customer", customer, "territory") or "").lower()
    if territory and territory not in ("all territories", "pakistan") and frappe.db.exists("Country", territory.title()):
        return False
    return True


def customer_sender(doctype, name):
    """The IPSOL mailbox a customer document's conversation should be sent from."""
    scopes = {(doctype, name)}
    case = _case_of(doctype, name)
    if case:
        scopes.add(("Opportunity", case))
    recipients = []
    for dt, dn in scopes:
        recipients += frappe.get_all("Communication", filters={"reference_doctype": dt, "reference_name": dn,
            "sent_or_received": "Received", "communication_medium": "Email"}, pluck="recipients", limit_page_length=200)
        if frappe.db.table_exists("IPSOL Conversation Link"):
            comms = frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": dt, "scope_name": dn,
                "state": "Included"}, pluck="communication", limit_page_length=500)
            if comms:
                recipients += frappe.get_all("Communication", filters={"name": ["in", comms],
                    "sent_or_received": "Received"}, pluck="recipients", limit_page_length=500)
    return pick_customer_sender(recipients, customer_is_pakistani(doctype, name, case))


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


def unique_messages(ids):
    """One entry per real email.

    ERPNext stores a separate Communication for every company mailbox that
    received the same email (for example crm@ and a staff mailbox). Keep the
    earliest copy of each Message-ID so a conversation never shows doubles.
    """
    if not ids:
        return set()
    rows = frappe.get_all("Communication", filters={"name": ["in", list(ids)]},
                          fields=["name", "message_id", "creation"], order_by="creation asc, name asc",
                          limit_page_length=0)
    keep, seen = set(), set()
    for row in rows:
        key = str(row.message_id or "").strip().strip("<>").lower()
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        keep.add(row.name)
    return keep
