"""Pure, conservative rules for RFQ references and forwarded customer inquiries.

Extracting a reference never proves party identity. Backend matching must also
verify the company, document, sender/recipient and unique supplier candidates.
"""

import re
from email.utils import getaddresses

# Separate identifiers are intentionally matched on both sides. Otherwise
# RFQ 4500010 can accidentally match 14500010 or 45000101.
REF_TOKEN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9][A-Za-z0-9._/-]{2,95}(?![A-Za-z0-9])")
FORWARDED_MARKER = re.compile(r"forwarded\s+message|begin\s+forwarded\s+message|original\s+message|forwarded\s+email", re.I)
FORWARDED_FROM = re.compile(r"(?:^|\n)\s*(?:\*\*)?\s*(?:from|sender|de|von|发件人)\s*(?:\*\*)?\s*[:：]\s*([^\n]{1,250})", re.I)
EMAIL = re.compile(r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}", re.I)
# Public provider domains never support domain-only supplier identification.
PUBLIC_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com",
    "yahoo.com", "yahoo.co.uk", "icloud.com", "aol.com", "qq.com", "163.com",
    "126.com", "mail.com", "protonmail.com", "msn.com", "ymail.com", "gmx.com",
})


def reference_present(text, reference):
    ref = (reference or "").strip()
    return len(ref) >= 3 and bool(re.search(
        r"(?<![A-Za-z0-9])" + re.escape(ref) + r"(?![A-Za-z0-9])", text or "", re.I,
    ))


def extract_reference_tokens(text, limit=500):
    candidates = []
    for match in REF_TOKEN.finditer(text or ""):
        value = match.group(0).rstrip(".,;")
        candidates.append(value)
        # A supplier might write RFQ-2026-4500010, whereas ERPNext stores a
        # longer document name and custom_internal_rfq_no = 4500010.
        candidates.extend(re.findall(r"(?<!\d)\d{5,16}(?!\d)", value))
        if len(candidates) >= limit * 2:
            break
    return list(dict.fromkeys(candidates))[:limit]


def rfq_reference_variants(name, internal_number=None):
    values = [str(x or "").strip() for x in (name, internal_number)]
    # ERPNext RFQs often use e.g. RFQ-2026-4500010 while suppliers reply with
    # just 4500010. Use only a reasonably long numeric final component.
    tail = re.search(r"(?:^|[-_/])(4500[0-9]+)$", values[0])
    if tail:
        values.append(tail.group(1))
    return list(dict.fromkeys(x for x in values if len(x) >= 3))


def forwarded_original_sender(plain_text, subject=""):
    """Return a sender explicitly present in forwarded email headers, not prose.

    The caller must verify this is an *internal* forward and resolve the
    extracted address against the customer/supplier context.
    """
    text = plain_text or ""
    if not (FORWARDED_MARKER.search(text) or re.match(r"^\s*(?:fw|fwd)\s*:", subject or "", re.I)):
        # ERPNext forwarded email HTML sometimes strips the marker but retains
        # two or more consecutive RFC-ish header lines.
        if not (re.search(r"(?im)^\s*from\s*:", text) and
                re.search(r"(?im)^\s*(?:to|sent|date|subject)\s*:", text)):
            return None
    for m in FORWARDED_FROM.finditer(text):
        raw = m.group(1)
        emails = [address.lower() for _, address in getaddresses([raw]) if address]
        if not emails:
            emails = [e.lower() for e in EMAIL.findall(raw)]
        if emails:
            return emails[0]
    # Some HTML-to-text conversions collapse consecutive header paragraphs into
    # one long line. This fallback only activates when a forwarded-message
    # marker or Fwd: subject is present, never on arbitrary body prose.
    if FORWARDED_MARKER.search(text) or re.match(r"^\s*(?:fw|fwd)\s*:", subject or "", re.I):
        candidate = re.search(r"\bfrom\s*:\s*([^\n]{1,250})", text, re.I)
        if candidate:
            address = EMAIL.search(candidate.group(1))
            if address:
                return address.group(0).lower()
    return None


def supplier_by_identity(emails, supplier_addresses, forwarded_email=None):
    """Find exactly one supplier from strong exact address evidence.

    supplier_addresses maps supplier names to sets of actual addresses.
    Returns (supplier or None, ambiguous).
    """
    observed = {str(v or "").strip().lower() for v in emails if v}
    if forwarded_email:
        observed.add(forwarded_email.lower())
    matches = [name for name, values in supplier_addresses.items() if observed & {
        str(a or "").strip().lower() for a in values if a
    }]
    return (matches[0], False) if len(matches) == 1 else (None, len(matches) > 1)


def supplier_by_unique_domain(sender, supplier_addresses, is_received=True):
    """Fallback only for a unique business domain of an inbound sender."""
    if not is_received or not sender or "@" not in sender:
        return None
    domain = sender.strip().lower().rsplit("@", 1)[-1]
    if domain in PUBLIC_DOMAINS or domain.startswith("mail."):
        return None
    owners = {
        name for name, values in supplier_addresses.items()
        if any(str(a or "").strip().lower().endswith("@" + domain) for a in values)
    }
    return next(iter(owners)) if len(owners) == 1 else None


def forwarded_customer_excerpt(plain, subject):
    """Extract only the external forwarded message, starting at its From header."""
    for header in re.finditer(r"(?:^|\n|\bforwarded message\b[^\w]*)\s*(?:from|sender|de|von|发件人)\s*[:：]",
                              plain or "", re.I):
        excerpt = plain[header.start():].lstrip()
        sender = forwarded_original_sender(excerpt, "Fwd: " + (subject or ""))
        if sender and EMAIL.fullmatch(sender):
            domain = sender.rsplit("@", 1)[1].lower()
            if domain not in ("ipsol-intl.com", "ngt-fzco.ae"):
                return sender, excerpt
    return None, ""
