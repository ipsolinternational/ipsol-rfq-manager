"""Outreach rules with no frappe import (unit-tested).

One Outreach Account per company. Its status runs from the first email to the
ERPNext Opportunity; side statuses stop the automatic emails."""

import math
import re

STATUSES = (
    "Not Contacted",
    "Intro Email Sent",
    "Visit Email Sent",
    "Called",
    "Visit Scheduled",
    "Profile & Data Shared",
    "Prequalified",
    "Inquiry Received",
    "Opportunity Created",
    # side statuses
    "Replied",
    "Call Back Later",
    "Not Interested",
    "Bounced",
    "Unsubscribed",
    "Not a Fit",
)
RANK = {
    "Not Contacted": 0, "Intro Email Sent": 1, "Visit Email Sent": 2, "Replied": 3, "Call Back Later": 3,
    "Called": 3, "Visit Scheduled": 4, "Profile & Data Shared": 5, "Prequalified": 6, "Inquiry Received": 7,
    "Opportunity Created": 8,
}
# no more automatic emails once a company is in any of these
NO_AUTO_EMAIL = ("Replied", "Called", "Call Back Later", "Visit Scheduled", "Profile & Data Shared",
                 "Prequalified", "Inquiry Received", "Opportunity Created", "Not Interested", "Bounced",
                 "Unsubscribed", "Not a Fit")
OUR_SUBJECT_MARK = "IPSOL"   # our outreach subjects start with this, so a plain reply is not an inquiry
CLOSED = ("Not Interested", "Bounced", "Unsubscribed", "Not a Fit", "Opportunity Created")

SIZE_PRIORITY = {"1000+": 1, "501-1000": 2, "201-500": 3, "51-200": 4, "11-50": 5}

CALL_OUTCOMES = (
    "No Answer",
    "Wrong Number",
    "Gatekeeper - Call Again",
    "Spoke - Follow Up",
    "Interested - Send Profile",
    "Visit Booked",
    "Call Back Later",
    "Not Interested",
    "Not a Fit",
)
# outcome -> status it moves the company to (None = stays where it is)
OUTCOME_STATUS = {
    "No Answer": None,
    "Wrong Number": None,
    "Gatekeeper - Call Again": None,
    "Spoke - Follow Up": "Called",
    "Interested - Send Profile": "Called",
    "Visit Booked": "Visit Scheduled",
    "Call Back Later": "Call Back Later",
    "Not Interested": "Not Interested",
    "Not a Fit": "Not a Fit",
}
# outcome -> days until the next call (None = no automatic next call)
OUTCOME_NEXT_CALL = {"No Answer": 1, "Wrong Number": None, "Gatekeeper - Call Again": 2, "Spoke - Follow Up": 7,
                     "Interested - Send Profile": 3, "Visit Booked": None, "Call Back Later": None,
                     "Not Interested": None, "Not a Fit": None}


def priority(size):
    """Queue order: biggest companies first."""
    return SIZE_PRIORITY.get((size or "").strip(), 6)


def _split(text):
    return [x.strip().lower() for x in re.split(r"[,\n]", text or "") if x.strip()]


def match_caller(rules, territory, size):
    """First rule whose territories and sizes both fit (an empty list = any)."""
    territory, size = (territory or "").strip().lower(), (size or "").strip().lower()
    for rule in rules or []:
        territories, sizes = _split(rule.get("territories")), _split(rule.get("sizes"))
        if territories and territory not in territories:
            continue
        if sizes and size not in sizes:
            continue
        if rule.get("caller"):
            return rule["caller"]
    return None


def status_after_call(current, outcome):
    new = OUTCOME_STATUS.get(outcome)
    if new is None:
        # an unanswered call on an emailed company still counts as "called"
        return "Called" if current in ("Intro Email Sent", "Visit Email Sent", "Replied") and \
            outcome not in ("No Answer", "Wrong Number", "Gatekeeper - Call Again") else current
    if new in CLOSED or new == "Call Back Later":
        return new
    return new if RANK.get(new, 0) >= RANK.get(current, 0) or current in CLOSED + ("Call Back Later",) \
        else current


def forward(current, new):
    """Move forward only (a later email must not undo a visit or an inquiry)."""
    if current in CLOSED and new not in ("Inquiry Received", "Opportunity Created"):
        return current
    return new if RANK.get(new, 0) >= RANK.get(current, 0) else current


def allowance(limit, sent_today, now_min, start_min, end_min, tick=5, per_tick_max=3):
    """How many emails to send in this 5-minute tick so `limit` is spread
    evenly over the sending window."""
    if limit <= 0 or now_min < start_min or now_min >= end_min or sent_today >= limit:
        return 0
    elapsed = min(1.0, (now_min - start_min + tick) / float(max(end_min - start_min, tick)))
    target = math.ceil(limit * elapsed)
    return max(0, min(per_tick_max, target - sent_today, limit - sent_today))


_UNSUB = re.compile(r"(\b(unsubscribe|remove me|stop (sending|emailing)|do not (email|contact))\b|^\W*(remove|stop)\W*$|"
                    r"^\W*(remove|stop)\W*\n)", re.I)
_NOT_INTERESTED = re.compile(r"\b(not interested|no requirement|no need)\b", re.I)
_BOUNCE_FROM = re.compile(r"(mailer-daemon|postmaster|mail delivery)", re.I)
_BOUNCE_SUBJECT = re.compile(r"(undeliver|delivery status notification|returned mail|delivery has failed|"
                             r"failure notice|mail delivery failed)", re.I)
_INQUIRY = re.compile(r"\b(rfq|r\.f\.q|enquiry|inquiry|request for (quotation|quote|price)|quotation for|"
                      r"please quote|price offer|tender)\b", re.I)


_QUOTE_START = re.compile(r"(\n\s*>|-{2,}\s*original message|_{5,}|\bfrom:\s.{0,200}?\bsent:|\nfrom:\s|"
                          r"\bon .{5,160}? wrote:|\n\s*sent from my|\u53d1\u4ef6\u4eba)", re.I | re.S)


def strip_quoted(text):
    """The reply only: drops our own email quoted below it (which contains the
    opt-out line and the word 'inquiry')."""
    text = "\n" + (text or "")
    match = _QUOTE_START.search(text)
    return (text[:match.start()] if match else text).strip()


def classify_incoming(sender, subject, body):
    """'bounce' | 'unsubscribe' | 'not_interested' | 'inquiry' | 'reply'."""
    if _BOUNCE_FROM.search(sender or "") or _BOUNCE_SUBJECT.search(subject or ""):
        return "bounce"
    first_part = strip_quoted(body)[:1500]
    subject = re.sub(r"^\s*((re|fw|fwd|aw)\s*:\s*)+", "", subject or "", flags=re.I)
    if _UNSUB.search(first_part):
        return "unsubscribe"
    if _NOT_INTERESTED.search(first_part[:400]):
        return "not_interested"
    if _INQUIRY.search(first_part) or (_INQUIRY.search(subject) and not subject.startswith(OUR_SUBJECT_MARK)):
        return "inquiry"
    return "reply"


def domain_of(value):
    """Company domain from an email address or a website."""
    value = (value or "").strip().lower()
    if "@" in value:
        value = value.rsplit("@", 1)[1]
    value = re.sub(r"^[a-z]+://", "", value).split("/")[0].split(":")[0]
    return value[4:] if value.startswith("www.") else value


FREE_MAIL = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com", "icloud.com", "aol.com",
             "yahoo.co.uk", "msn.com", "proton.me", "protonmail.com"}


def bounced_addresses(body):
    """Addresses mentioned in a bounce message."""
    return sorted(set(m.lower() for m in re.findall(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+", body or "")))
