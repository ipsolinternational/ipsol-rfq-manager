from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "public" / "js" / "shared.js").read_text()
CSS = (ROOT / "public" / "css" / "ipsol_comms.css").read_text()
PY = (ROOT / "services" / "conversations.py").read_text()


def test_attachments_sit_under_the_reply_buttons():
    assert "attachmentBar(msg.attachments, msg.hidden_images).appendTo(head)" in JS
    assert "attachmentBar(m.attachments, m.hidden_images).prependTo(target)" in JS
    assert "const files = $(\"<div class='ipsol-attachments'>\").appendTo(reader)" not in JS


def test_cards_and_signature_images():
    assert ".ipsol-attach-card" in CSS and ".ipsol-attach-icon.is-pdf" in CSS
    assert '"file_size"' in PY and "hidden_images" in PY and "_is_email_decoration(f)" in PY


def test_every_child_table_gets_download_and_upload():
    assert '$(document).on("form-refresh", (e, frm) => ipsolBulkEdit(frm))' in JS
    assert "df.allow_bulk_edit = 1" in JS and "grid.setup_allow_bulk_edit()" in JS
