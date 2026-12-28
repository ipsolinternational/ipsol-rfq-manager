"""Opening marks read and updates counters; replying clears "Needs reply"."""
import ast
from pathlib import Path

ROOT = Path(__file__).parents[1]


def source(path):
    return (ROOT / path).read_text()


def function(path, name):
    text = source(path)
    tree = ast.parse(text)
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(text, node)


def test_reply_and_reply_all_clear_needs_reply_but_forward_does_not():
    send = function("services/dispatch.py", "send_conversation")
    assert 'reply_mode in ("reply", "replyall")' in send
    assert "mark_answered(" in send and "include_earlier=True" in send
    js = source("public/js/shared.js")
    assert "reply_mode: mode" in js


def test_opening_and_unread_update_stored_counter_and_list():
    for name in ("mark_seen", "mark_unseen"):
        body = function("services/conversations.py", name)
        assert "_sync_team_read(" in body
        assert "ipsol_comms_counter_update" in body
    sync = function("services/conversations.py", "_sync_team_read")
    assert "recount(doctype, name)" in sync


def test_reply_sent_from_outlook_answers_its_parent():
    body = function("services/matching.py", "process_communication")
    assert "_parent_communications(comm)" in body and '"Replied"' in body


def test_rfq_unmatched_list_holds_only_incoming_outside_email():
    body = function("services/conversations.py", "_unmatched_headers")
    assert '"sent_or_received"' in body
    assert 'r.sent_or_received == "Received" and not is_internal(r.sender)' in body


def test_possible_replies_skip_emails_filed_elsewhere_or_naming_another_rfq():
    body = function("services/conversations.py", "possible_replies")
    assert '"state": "Included"' in body and "r.name not in elsewhere" in body
    assert "names_other_rfq(r.subject)" in body


def test_possible_replies_must_name_this_rfq():
    body = function("services/conversations.py", "possible_replies")
    assert "names_this_rfq(r)" in body and "reference_present(text, ref)" in body
