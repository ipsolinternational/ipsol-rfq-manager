"""Customer confidentiality toward suppliers.

Nothing that goes to a supplier (RFQ items, RFQ text, supplier emails) may name the
customer or carry the customer's own references. Before an RFQ is submitted or a
supplier email is sent, the text is checked against the customer of the linked
Opportunity: its name, its distinctive name word, its email domain and its RFQ /
datasheet numbers. Any hit stops the send with a clear message.
"""

import re

import frappe

GENERIC = {"limited", "private", "company", "group", "engineering", "industries", "industrial", "international",
           "trading", "general", "services", "solutions", "systems", "holding", "holdings", "corporation",
           "pakistan", "heavy", "national", "united", "global", "the", "and", "pvt", "ltd", "llc", "fzco", "fze"}


def norm(text):
    """Pure: lower-case letters and digits only, so 'IEBD-1770' and 'IEBD1770' match."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def customer_terms(name=None, customer_name=None, emails=(), references=()):
    """Pure: the words that identify a customer."""
    terms = set()
    for value in (name, customer_name):
        if value and len(norm(value)) >= 4:
            terms.add(norm(value))
            first = re.split(r"[\s\-(),.&]+", value.strip())[0]
            if len(first) >= 4 and first.lower() not in GENERIC:
                terms.add(norm(first))
    for email in emails or ():
        domain = (email or "").split("@")[-1].lower()
        stem = domain.split(".")[0] if "." in domain else ""
        if len(stem) >= 3 and stem not in ("gmail", "yahoo", "hotmail", "outlook", "live", "icloud"):
            terms.add(norm(stem))
    for ref in references or ():
        ref = (ref or "").strip()
        if re.search(r"\d", ref) and len(norm(ref)) >= 4:
            terms.add(norm(ref))
            for part in re.findall(r"[A-Za-z]+-?\d[\w\-]*", ref):   # e.g. "IEBD-1770" inside a long reference
                if len(norm(part)) >= 4:
                    terms.add(norm(part))
    return {t for t in terms if t}


def find_terms(text, terms):
    """Pure: which customer terms appear in the text."""
    n = norm(text)
    return sorted(t for t in terms if t and t in n)


def terms_for_opportunity(opportunity):
    if not opportunity or not frappe.db.exists("Opportunity", opportunity):
        return set()
    opp = frappe.get_doc("Opportunity", opportunity)
    party = opp.get("party_name")
    customer_name = opp.get("customer_name")
    if opp.get("opportunity_from") == "Customer" and party:
        customer_name = frappe.db.get_value("Customer", party, "customer_name") or customer_name
    emails = [opp.get("contact_email")]
    refs = [opp.get("custom_customer_rfq_number")]
    refs += re.findall(r"[A-Za-z]{2,}-?\d{3,}", opp.get("title") or "")
    terms = customer_terms(party if opp.get("opportunity_from") == "Customer" else None, customer_name, emails,
                           [r for r in refs if r])
    terms.discard(norm(opp.name))
    return terms


def rfq_text(doc):
    parts = [doc.get("custom_rfq_product_name"), doc.get("message_for_supplier"), doc.get("subject")]
    for row in doc.get("items") or []:
        parts += [row.get("item_code"), row.get("item_name"), row.get("description")]
    return "\n".join(p for p in parts if p)


def check_rfq(doc, method=None):
    """before_submit: stop an RFQ that would show the customer to suppliers."""
    hits = find_terms(rfq_text(doc), terms_for_opportunity(doc.get("opportunity")))
    if hits:
        frappe.throw("Customer confidentiality: this RFQ shows customer names or references to suppliers ("
                     + ", ".join(hits) + "). Remove them from the item codes, item names, descriptions "
                     "and RFQ text before submitting.", title="Customer name in RFQ")


def check_supplier_email(doc, subject, body_html):
    """Called before any email to a supplier on an RFQ."""
    text = re.sub(r"<[^>]+>", " ", body_html or "")
    text = re.split(r"(?im)^\s*(from:|on .{5,80} wrote:|-----original)", text)[0]
    hits = find_terms((subject or "") + "\n" + text, terms_for_opportunity(doc.get("opportunity")))
    if hits:
        frappe.throw("Customer confidentiality: this supplier email mentions the customer ("
                     + ", ".join(hits) + "). Remove it before sending.", title="Customer name in email")
