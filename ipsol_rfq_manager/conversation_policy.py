"""Pure, reusable conversation matching rules (no database side effects)."""
import re
from email.utils import getaddresses
from hashlib import sha256
from html import escape
from html.parser import HTMLParser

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
    # A reply to our own sent email targets its To recipients, not our mailbox
    # or everyone in CC. Neither operating company's internal inbox is a party.
    primary = addresses(message.get("sender") if message.get("sent_or_received") == "Received" else message.get("recipients"))
    primary = {address for address in primary - own if not is_internal(address)}
    cc = (addresses(message.get("recipients"), message.get("cc")) - own - primary) if reply_all else set()
    cc = {address for address in cc if not is_internal(address)}
    return ", ".join(sorted(primary)), ", ".join(sorted(cc))


def conversation_section(message, side="customer"):
    """Classify an already-authorized header; never discover unrelated email."""
    if side == "supplier":
        return "supplier", "Supplier Email" if message.get("sent_or_received") == "Received" else "Sent to Supplier"
    sender_internal = is_internal(message.get("sender"))
    recipients = addresses(message.get("recipients"), message.get("cc"))
    external = {address for address in recipients if not is_internal(address)}
    if sender_internal and not external:
        intake = any(address.startswith("crm@") and is_internal(address) for address in recipients)
        return "internal", "Internal Forward to CRM" if intake else "Internal Team Email"
    if message.get("sent_or_received") == "Received" and addresses(message.get("sender")) and not sender_internal:
        return "customer", "Customer Email"
    if external and (sender_internal or message.get("sent_or_received") == "Sent"):
        return "customer", "Sent to Customer"
    return "other", "Other Deal Email"


class _EmailText(HTMLParser):
    """Line-aware text for conservative forwarded-header extraction."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.blocked = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.blocked += 1
        if not self.blocked and tag in ("br", "p", "div", "tr", "li", "blockquote", "hr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.blocked = max(0, self.blocked - 1)
        if not self.blocked and tag in ("p", "div", "tr", "li", "blockquote"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.blocked:
            self.parts.append(data)


def forwarded_customer(message):
    """Extract only a well-formed external inquiry from an internal forward.

    The source Communication remains the identity. Plain extracted content is
    escaped deliberately: internal introduction text must not enter a customer's
    quoted history, and forwarded HTML must not provide active page content.
    """
    if conversation_section(message)[0] != "internal" or message.get("sent_or_received") != "Received":
        return None
    raw = str(message.get("content") or "")
    if re.search(r"<(?:p|div|br|table|blockquote|span)\b", raw, re.I):
        parser = _EmailText()
        parser.feed(raw)
        plain = "".join(parser.parts)
    else:
        plain = raw
    plain = plain.replace("\r", "").replace("\xa0", " ")
    # Outlook can flatten adjacent labelled spans into one text line.
    plain = re.sub(r"(?<!\n)(?=\b(?:From|Sent|Date|To|Cc|Subject):)", "\n", plain, flags=re.I)
    lines = plain.splitlines()
    for start, line in enumerate(lines):
        if not re.match(r"^\s*From\s*:", line, re.I):
            continue
        headers = {}
        end = start
        for index in range(start, min(start + 20, len(lines))):
            value = lines[index].strip()
            if not value:
                continue
            match = re.match(r"^(From|Sent|Date|To|Cc|Subject)\s*:\s*(.*)$", value, re.I)
            if not match:
                break
            headers[match.group(1).lower()] = match.group(2).strip()
            end = index + 1
        sender = addresses(headers.get("from"))
        if len(sender) != 1 or is_internal(next(iter(sender), "")) or not headers.get("subject") or not (headers.get("date") or headers.get("sent")):
            continue
        body = "\n".join(lines[end:]).strip()
        if not body:
            continue
        return {
            "source_communication": message.get("name"),
            "sender": next(iter(sender)), "sender_full_name": getaddresses([headers["from"]])[0][0],
            "recipients": headers.get("to", ""), "cc": headers.get("cc", ""),
            "subject": re.sub(r"^(?:(?:re|fw|fwd):\s*)+", "", headers["subject"], flags=re.I),
            "communication_date": headers.get("date") or headers.get("sent"),
            "content": "<p>" + escape(body).replace("\n", "<br>") + "</p>",
            "sent_or_received": "Received", "role_label": "Extracted Customer Inquiry",
        }
    return None
