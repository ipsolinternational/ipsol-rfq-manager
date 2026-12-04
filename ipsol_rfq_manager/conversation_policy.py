"""Pure, reusable conversation matching rules (no database side effects)."""
import re
from email.utils import getaddresses
from hashlib import sha256

CUSTOMER_TYPES = ("Lead", "Opportunity", "Quotation", "Sales Order", "Delivery Note", "Sales Invoice")
SUPPLIER_TYPES = ("Request for Quotation", "Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice")
DOCUMENT_TYPES = CUSTOMER_TYPES + SUPPLIER_TYPES
INTERNAL_DOMAINS = frozenset(("ipsol-intl.com", "ngt-fzco.ae"))


def addresses(*values):
    return {address.strip().lower() for _, address in getaddresses([str(value or "") for value in values]) if "@" in address}


def is_internal(value, domains=INTERNAL_DOMAINS):
    parsed = addresses(value)
    return bool(parsed) and all(address.rsplit("@", 1)[1] in domains for address in parsed)


def reference_matches(reference, text):
    """A complete reference, never a numeric substring (123 must not match 1234)."""
    reference = (reference or "").strip()
    if len(reference) < 3:
        return False
    return bool(re.search(r"(?<![\w-])" + re.escape(reference) + r"(?![\w-])", text or "", re.I))


def company_domain(company):
    company = (company or "").strip().lower()
    if company.startswith("ipsol"):
        return "ipsol-intl.com"
    if company.startswith("nikeon"):
        return "ngt-fzco.ae"
    return None


def scope_key(doctype, name, supplier=None):
    return sha256("\x1f".join((doctype, name, supplier or "")).encode()).hexdigest()


def opposite_addresses(message):
    if message.get("sent_or_received") == "Received":
        return addresses(message.get("sender"))
    return addresses(message.get("recipients"), message.get("cc"))


def reply_recipients(message, own_addresses, reply_all=False):
    own = addresses(*own_addresses)
    primary = opposite_addresses(message) - own
    cc = (addresses(message.get("recipients"), message.get("cc")) - own - primary) if reply_all else set()
    return ", ".join(sorted(primary)), ", ".join(sorted(cc))
