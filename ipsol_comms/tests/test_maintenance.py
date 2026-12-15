"""Daily database prune: only log rows we never need."""
from pathlib import Path

ROOT = Path(__file__).parents[1]
SRC = (ROOT / "services" / "maintenance.py").read_text()


def _is_bounce(reason):
    ns = {}
    start = SRC.index("BOUNCE_REASONS =")
    end = SRC.index("def _prune_unhandled")
    exec(SRC[start:end], ns)
    return ns["is_bounce_reason"](reason)


def test_bounce_reasons():
    assert _is_bounce("delivery status notification")
    assert _is_bounce("  Null Return-Path")
    assert _is_bounce("Auto-Submitted: auto-generated")
    assert not _is_bounce("Traceback ... OutgoingEmailError")
    assert not _is_bounce(None)


def test_prune_keeps_audit_and_unimported_mail():
    # Unhandled emails are removed only when bounced or already saved as a Communication.
    assert "EXISTS (SELECT 1 FROM `tabCommunication` c WHERE c.message_id = ue.message_id)" in SRC
    for kept in ('"Version"', '"Access Log"', '"Email Queue"', '"Communication",'):
        assert kept not in SRC.split("KEEP_DAYS =")[1].split("\n")[0]
    assert 'frappe.only_for("System Manager")' in SRC
    hooks = (ROOT / "hooks.py").read_text()
    assert "ipsol_comms.services.maintenance.daily" in hooks


def test_size_guard_and_recycle_bin():
    assert 'frappe.db.delete("Deleted Document", {"deleted_doctype": ["in", list(LOG_DOCTYPES)]})' in SRC
    assert "LIMIT_MB = 700" in SRC and "OPTIMIZE TABLE" in SRC
    # Logs are removed with frappe.db.delete, which skips the recycle bin.
    assert "delete_doc(" not in SRC
