"""Pure scheduling and quota rules, testable without a running Frappe bench."""

from datetime import datetime, timedelta


def domain_of(address):
    return str(address or "").strip().lower().rsplit("@", 1)[-1]


def allow_attempt(reservations, sender, stage, normal_limit=60, rfq_limit=120,
                  new_recipients=1, total_limit=120, reply_reserve=20):
    """Two separate hourly limits per sending domain (ipsol-intl.com, ngt-fzco.ae).

    RFQ emails (invitations and reminders, any stage other than "Direct") may use
    up to ``rfq_limit`` recipients per domain per rolling hour; normal emails
    (customer and supplier replies, forwards, new emails: stage "Direct") up to
    ``normal_limit``. One bucket never uses up the other.

    The caller serializes the reservation and query under a DB row lock.
    Each item is (from_email, stage, recipient_count), or a backwards-compatible
    (from_email, stage), already filtered to the rolling hour.
    """
    domain = domain_of(sender)
    norm = [(row[0], row[1], int(row[2] if len(row) > 2 else 1)) for row in reservations]
    same = [(st, n) for addr, st, n in norm if domain_of(addr) == domain]
    count = int(new_recipients)
    if count <= 0:
        return False
    # Owner rule: never more than ``total_limit`` emails per sending domain per
    # rolling hour, RFQ and normal emails together. ``reply_reserve`` slots are
    # always kept free for customer/supplier replies, so bulk RFQ invitations
    # can never block a reply for an hour.
    total_used = sum(n for st, n in same)
    direct_used = sum(n for st, n in same if st == "Direct")
    rfq_used = total_used - direct_used
    if total_limit and total_used + count > int(total_limit):
        return False
    if stage == "Direct":
        return direct_used + count <= int(normal_limit)
    rfq_cap = int(rfq_limit)
    if total_limit:
        rfq_cap = min(rfq_cap, int(total_limit) - max(direct_used, int(reply_reserve)))
    return rfq_used + count <= rfq_cap


def reminder_due(sent_at, now, first=3, second=7):
    if isinstance(sent_at, str):
        sent_at = datetime.fromisoformat(sent_at.replace("Z", "+00:00"))
    if isinstance(now, str):
        now = datetime.fromisoformat(now.replace("Z", "+00:00"))
    elapsed = now - sent_at
    result = []
    if elapsed >= timedelta(days=int(first)):
        result.append("Reminder 1")
    if elapsed >= timedelta(days=int(second)):
        result.append("Reminder 2")
    return result


def reminder_window_open(transaction_date, schedule_date, today, max_age_days=30):
    """Reminders only while the RFQ is live: not after its quote deadline and not on RFQs
    older than ``max_age_days`` - so switching reminders on never chases closed enquiries."""
    from datetime import date
    def as_date(x):
        if x is None or x == "":
            return None
        if isinstance(x, datetime):
            return x.date()
        if isinstance(x, date):
            return x
        return date.fromisoformat(str(x)[:10])
    t = as_date(today)
    deadline = as_date(schedule_date)
    start = as_date(transaction_date)
    if deadline and t > deadline:
        return False
    if start and (t - start).days > int(max_age_days):
        return False
    return True


def permanent_smtp_reject(error):
    """Recognize an explicit permanent mailbox rejection, not arbitrary 5xx content."""
    import re
    message = str(error or "").lower()
    permanent_code = bool(re.search(r"\b(?:550|551|553|554)\b|\b5\.1\.1\b", message))
    mailbox_reason = any(s in message for s in (
        "user unknown", "unknown user", "no such user", "mailbox unavailable",
        "recipient address rejected", "invalid recipient", "address does not exist",
        "recipient not found", "unknown recipient",
    ))
    return permanent_code and mailbox_reason


def has_signature(html):
    """Pure: does an email body already carry a sign-off / signature?"""
    import re as _re
    text = _re.sub(r"<[^>]+>", " ", html or "").lower()
    return any(w in text for w in ("best regards", "kind regards", "regards,", "sincerely", "thanks & regards",
                                   "thanks and regards"))


_SIGNOFF = r"(?:best|kind|warm|warmest)?\s*regards|thanks\s*(?:&amp;|&|and)\s*regards|sincerely|yours\s+(?:sincerely|faithfully|truly)"


def _norm_text(html):
    import html as _html
    import re as _re
    text = _re.sub(r"<(script|style)\b.*?</\1>", " ", html or "", flags=_re.S | _re.I)
    text = _html.unescape(_re.sub(r"<[^>]+>", " ", text))
    text = text.replace("\u2013", "-").replace("\u2014", "-").replace("\xa0", " ")
    return _re.sub(r"\s+", " ", text).strip().lower()


def split_quoted(html):
    """Pure: (new part, quoted earlier thread) of an email body. The thread starts at the
    first quote marker; earlier signatures inside it must never count as this email's."""
    import re as _re
    body = html or ""
    low = body.lower()
    marks = [low.find(m) for m in ('class="ipsol-quoted-thread"', "class='ipsol-quoted-thread'", "<blockquote",
                                   'class="gmail_quote', "-----original message")]
    marks = [m for m in marks if m >= 0]
    if not marks:
        return body, ""
    i = min(marks)
    if low[i] != "<" and not low.startswith("-----", i):
        i = low.rfind("<", 0, i)
        i = max(i, 0)
    return body[:i], body[i:]


def signature_fingerprint(signature_html):
    """Pure: the distinctive text of a saved signature (its opening sign-off removed)."""
    import re as _re
    text = _norm_text(signature_html)
    text = _re.sub(r"^(?:" + _SIGNOFF + r")\s*[,.!]?\s*", "", text)
    return text[:60].strip()


def carries_signature(html, signature_html):
    """Pure: does the new (unquoted) part of the body already hold this saved signature?"""
    fp = signature_fingerprint(signature_html)
    if not fp:
        return False
    new, _ = split_quoted(html)
    return fp in _norm_text(new)


def strip_trailing_signoff(html):
    """Pure: drop a bare closing line such as <p>Best regards,</p> left at the end of the
    new text, so the saved signature (which opens with its own sign-off) is not doubled."""
    import re as _re
    pattern = (r"(?:(?<=>)|^)\s*(?:<(?:p|div)[^>]*>\s*)?(?:<(?:b|strong|span)[^>]*>\s*)?(?:" + _SIGNOFF + r")\s*[,.!]?\s*"
               r"(?:</(?:b|strong|span)>\s*)?(?:</(?:p|div)>|<br\s*/?>)?(?:\s|<p>\s*<br\s*/?>\s*</p>|<br\s*/?>)*$")
    return _re.sub(pattern, "", html or "", flags=_re.I)


def add_signature(html, signature_html):
    """Pure: put the saved signature, exactly as saved (its HTML, design and colours
    untouched), under the new text and above any quoted thread, unless it is already there."""
    if not signature_html or carries_signature(html, signature_html):
        return html or ""
    new, quoted = split_quoted(html)
    return strip_trailing_signoff(new) + "<p><br></p>" + signature_html + quoted


def has_quoted_thread(html):
    """Pure: does a reply already include the earlier email (quoted thread)?"""
    low = (html or "").lower()
    return "<blockquote" in low or "ipsol-quoted-thread" in low or "-----original message" in low
