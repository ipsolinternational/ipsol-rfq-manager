from datetime import datetime, timedelta
from ipsol_comms.services.policy import allow_attempt, reminder_due, permanent_smtp_reject


def test_two_reminders_only_day_three_and_seven():
    t = datetime(2026, 12, 1, 8, 0)
    assert reminder_due(t, t + timedelta(days=2)) == []
    assert reminder_due(t, t + timedelta(days=3)) == ["Reminder 1"]
    assert reminder_due(t, t + timedelta(days=6)) == ["Reminder 1"]
    assert reminder_due(t, t + timedelta(days=7)) == ["Reminder 1", "Reminder 2"]
    assert reminder_due(t, t + timedelta(days=300)) == ["Reminder 1", "Reminder 2"]


def test_rfq_and_normal_limits_are_separate_buckets_per_domain():
    # Combined 120/hour; RFQs stop at 100 so 20 slots stay free for replies.
    rfq = [("proc@ngt-fzco.ae", "Initial")] * 99
    assert allow_attempt(rfq, "proc@ngt-fzco.ae", "Initial")
    assert not allow_attempt(rfq + [("proc@ngt-fzco.ae", "Reminder 1")], "proc@ngt-fzco.ae", "Initial")
    # A full RFQ bucket never blocks a normal reply from the same domain.
    assert allow_attempt(rfq + [("proc@ngt-fzco.ae", "Reminder 1")], "sales@ngt-fzco.ae", "Direct")
    normal = [("sales@ipsol-intl.com", "Direct")] * 60
    assert not allow_attempt(normal, "ahmad.ali@ipsol-intl.com", "Direct")
    # ...and a full normal bucket never blocks RFQ invitations.
    assert allow_attempt(normal, "proc@ipsol-intl.com", "Initial")


def test_domains_are_counted_separately():
    rows = [("crm@ipsol-intl.com", "Direct")] * 60 + [("proc@ipsol-intl.com", "Initial")] * 120
    assert not allow_attempt(rows, "proc@ipsol-intl.com", "Initial")
    assert not allow_attempt(rows, "sales@ipsol-intl.com", "Direct")
    assert allow_attempt(rows, "proc@ngt-fzco.ae", "Initial")
    assert allow_attempt(rows, "sales@ngt-fzco.ae", "Direct")


def test_quota_exact_boundaries():
    assert allow_attempt([], "a@example.com", "Initial", 60, 120)
    assert allow_attempt([("a@example.com", "Direct")] * 59, "a@example.com", "Direct")
    assert not allow_attempt([("a@example.com", "Direct")] * 60, "a@example.com", "Direct")
    assert allow_attempt([("a@example.com", "Initial")] * 99, "a@example.com", "Reminder 2")
    assert not allow_attempt([("a@example.com", "Initial")] * 100, "a@example.com", "Reminder 2")
    # total 120: 100 RFQ + 20 replies is full for both
    full = [("a@example.com", "Initial")] * 100 + [("a@example.com", "Direct")] * 20
    assert not allow_attempt(full, "a@example.com", "Direct")
    # 40 replies leave only 80 for RFQs
    mix = [("a@example.com", "Direct")] * 40 + [("a@example.com", "Initial")] * 79
    assert allow_attempt(mix, "a@example.com", "Initial")
    assert not allow_attempt(mix + [("a@example.com", "Initial")], "a@example.com", "Initial")
    assert not allow_attempt([], "a@example.com", "Direct", new_recipients=0)


def test_permanent_email_reject_detection():
    assert permanent_smtp_reject("550 5.1.1 User unknown")
    assert permanent_smtp_reject("553 Recipient address rejected")
    assert not permanent_smtp_reject("421 temporary connection timeout")
    assert not permanent_smtp_reject("550 policy rejection (not an invalid mailbox)")


def test_reply_all_counts_every_recipient_against_normal_limit():
    reservations = [("sales@ngt-fzco.ae", "Direct", 1)] * 55
    assert allow_attempt(reservations, "proc@ngt-fzco.ae", "Direct", new_recipients=5)
    assert not allow_attempt(reservations, "proc@ngt-fzco.ae", "Direct", new_recipients=6)


def test_reminder_window_only_for_live_rfqs():
    from datetime import date, datetime
    from ipsol_comms.services.policy import reminder_window_open
    now = datetime(2026, 12, 23, 10, 0)
    assert reminder_window_open("2026-12-15", "2026-12-29", now) is True
    assert reminder_window_open("2026-12-15", "2026-12-22", now) is False      # deadline passed
    assert reminder_window_open("2026-11-01", None, now) is False              # older than 30 days
    assert reminder_window_open(date(2026, 12, 20), date(2026, 12, 23), now) is True   # deadline day itself


def test_owner_limits_rfq_120_normal_60_total_180():
    p = "proc@ngt-fzco.ae"
    assert not allow_attempt([(p, "Initial")] * 120, p, "Initial")
    assert allow_attempt([(p, "Initial")] * 119, p, "Reminder 1")
    assert allow_attempt([(p, "Initial")] * 120 + [(p, "Direct")] * 59, p, "Direct")
    assert not allow_attempt([(p, "Initial")] * 120 + [(p, "Direct")] * 60, p, "Direct")
