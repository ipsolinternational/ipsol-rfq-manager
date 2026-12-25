"""Pure scheduling and quota rules, testable without a running Frappe bench."""

from datetime import datetime, timedelta


def domain_of(address):
    return str(address or "").strip().lower().rsplit("@", 1)[-1]


def allow_attempt(reservations, sender, stage, normal_limit=60, rfq_limit=120,
                  new_recipients=1):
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
    if stage == "Direct":
        used = sum(n for st, n in same if st == "Direct")
        return used + count <= int(normal_limit)
    used = sum(n for st, n in same if st != "Direct")
    return used + count <= int(rfq_limit)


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


def has_quoted_thread(html):
    """Pure: does a reply already include the earlier email (quoted thread)?"""
    low = (html or "").lower()
    return "<blockquote" in low or "ipsol-quoted-thread" in low or "-----original message" in low
