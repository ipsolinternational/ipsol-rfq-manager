from datetime import datetime, timedelta
from ipsol_comms.services.policy import allow_attempt, reminder_due, permanent_smtp_reject


def test_two_reminders_only_day_three_and_seven():
    t = datetime(2026, 12, 1, 8, 0)
    assert reminder_due(t, t + timedelta(days=2)) == []
    assert reminder_due(t, t + timedelta(days=3)) == ["Reminder 1"]
    assert reminder_due(t, t + timedelta(days=6)) == ["Reminder 1"]
    assert reminder_due(t, t + timedelta(days=7)) == ["Reminder 1", "Reminder 2"]
    assert reminder_due(t, t + timedelta(days=300)) == ["Reminder 1", "Reminder 2"]


def test_rfq_quota_independent_from_domain_total():
    rows = [("proc@ngt-fzco.ae", "Initial")] * 119
    assert allow_attempt(rows, "proc@ngt-fzco.ae", "Initial")
    assert not allow_attempt(rows + [("proc@ngt-fzco.ae", "Reminder 1")], "proc@ngt-fzco.ae", "Initial")
    # Direct customer reply can use remaining domain capacity.
    assert allow_attempt(rows + [("proc@ngt-fzco.ae", "Reminder 1")], "proc@ngt-fzco.ae", "Direct")


def test_domain_limit_counts_app_direct_messages():
    rows = [("crm@ipsol-intl.com", "Direct")] * 100 + [("proc@ipsol-intl.com", "Initial")] * 80
    assert not allow_attempt(rows, "proc@ipsol-intl.com", "Initial")
    assert allow_attempt(rows, "proc@ngt-fzco.ae", "Initial")


def test_quota_exact_boundaries():
    assert allow_attempt([], "a@example.com", "Initial", 180, 120)
    assert allow_attempt([("a@example.com", "Direct")] * 179, "a@example.com", "Initial")
    assert not allow_attempt([("a@example.com", "Direct")] * 180, "a@example.com", "Direct")


def test_permanent_email_reject_detection():
    assert permanent_smtp_reject("550 5.1.1 User unknown")
    assert permanent_smtp_reject("553 Recipient address rejected")
    assert not permanent_smtp_reject("421 temporary connection timeout")
    assert not permanent_smtp_reject("550 policy rejection (not an invalid mailbox)")


def test_reply_all_counts_every_recipient_against_domain_limit():
    reservations = [("proc@ngt-fzco.ae", "Initial", 1)] * 175
    assert allow_attempt(reservations, "crm@ngt-fzco.ae", "Direct", new_recipients=5)
    assert not allow_attempt(reservations, "crm@ngt-fzco.ae", "Direct", new_recipients=6)
