from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_desk_page_and_live_refresh_are_wired():
    hooks = (ROOT / "ipsol_comms" / "hooks.py").read_text()
    page = (ROOT / "ipsol_comms" / "ipsol_comms" / "page" / "ipsol_desk" / "ipsol_desk.js").read_text()
    desk = (ROOT / "ipsol_comms" / "services" / "desk.py").read_text()
    assert "desk_home.js" in hooks and "services.desk.notify" in hooks
    assert "ipsol_desk_refresh" in page and "ipsol_desk_refresh" in desk
    assert "answer_question" in page and "check_permission(\"write\")" in desk
    assert "has_permission(doctype, \"read\")" in desk
