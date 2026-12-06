"""Pure scheduling and quota rules, testable without a running Frappe bench."""

from datetime import datetime, timedelta


def domain_of(address):
    return str(address or "").strip().lower().rsplit("@", 1)[-1]


def allow_attempt(reservations, sender, stage, domain_limit=180, rfq_limit=120,
                  new_recipients=1):
    """Count every queued or sent app-controlled attempt in the last hour.

    The caller serializes the reservation and query under a DB row lock.
    Each item is (from_email, stage, recipient_count), or a backwards-compatible
    (from_email, stage), already filtered to the rolling hour.
    """
    domain = domain_of(sender)
    norm = [(row[0], row[1], int(row[2] if len(row)>2 else 1)) for row in reservations]
    domain_uses = sum(n for addr, _, n in norm if domain_of(addr) == domain)
    rfq_uses = sum(n for addr, st, n in norm if domain_of(addr) == domain and st != "Direct")
    count = int(new_recipients)
    return count > 0 and domain_uses + count <= int(domain_limit) and (
        stage == "Direct" or rfq_uses + count <= int(rfq_limit))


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
