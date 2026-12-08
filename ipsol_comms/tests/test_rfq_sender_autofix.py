from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_stale_rfq_sender_is_corrected_not_blocking():
    src = (ROOT / "services" / "dispatch.py").read_text()
    assert "Select this company’s procurement account and save" not in src
    assert "def set_company_sender(doc, method=None)" in src
    assert "doc.custom_ipsol_sender_account = valid_account" in src


def test_rfq_validate_hook_and_form_replace_stale_sender():
    hooks = (ROOT / "hooks.py").read_text()
    assert '"validate": "ipsol_comms.services.dispatch.set_company_sender"' in hooks
    js = (ROOT / "public" / "js" / "rfq.js").read_text()
    assert "frm.doc.custom_ipsol_sender_account !== result.message.account" in js
    assert "if (frm.doc.custom_ipsol_sender_account) return;" not in js
