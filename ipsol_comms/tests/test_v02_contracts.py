"""Staging release regression contracts; ERPNext runtime tests remain mandatory."""
import ast
from pathlib import Path

from ipsol_comms.services.sender_policy import required_rfq_sender, sender_allowed
from ipsol_comms.services.reference_rules import reference_present, forwarded_original_sender

ROOT = Path(__file__).parents[2] / "ipsol_comms"


def read(path):
    return (ROOT / path).read_text()


def test_company_procurement_senders_are_isolated():
    assert required_rfq_sender("IPSOL INTERNATIONAL (Pvt) Ltd", "IPSOL") == "proc@ipsol-intl.com"
    assert required_rfq_sender("NIKEON GENERAL TRADING - FZCO", "NGT") == "proc@ngt-fzco.ae"
    assert not sender_allowed("IPSOL INTERNATIONAL", "IPSOL", "proc@ngt-fzco.ae")
    assert not sender_allowed("NIKEON", "NGT", "proc@ipsol-intl.com")
    dispatch = read("services/dispatch.py")
    assert "_sender_for_rfq(rfq)" in dispatch
    assert "required_company_rfq_sender(company)" in dispatch
    assert "resolve_sender(company, sender)" in dispatch


def test_conversation_can_be_unlinked_and_restored_without_deleting_email():
    front = read("public/js/shared.js")
    back = read("services/conversations.py")
    matching = read("services/matching.py")
    assert "Unlink Email" in front and "Restore Unlinked" in front
    assert 'action:"Excluded"' in front and 'action:"Included"' in front
    assert 'def excluded_headers(' in back and 'def manual_link(' in back
    assert "Manual Unlink:" in back and "Manual Unlink:%" in matching
    assert '"state": "Excluded"' in matching
    assert "frappe.delete_doc(\"Communication\"" not in front + back + matching


def test_tiles_are_all_searchable_and_sorted_unread_then_newest_with_quote_ids():
    front = read("public/js/shared.js")
    backend = read("services/conversations.py")
    assert "Show more suppliers" not in front
    assert "ipsol-sup-list" in front and "ipsol-sup-row" in front and "ipsol-sup-head" in front
    assert "Search supplier or email" in front
    assert "RFQ_FILTERS" in front and '"Offer received"' in front and '"Not our product"' in front
    assert "{0} received · {1} total" in front and "{0} unread" in front
    assert "Supplier Quotation" in front and "t.quotations" in front
    assert 'tiles.sort(key=lambda x: (x["unread"] > 0, x["last_activity"]), reverse=True)' in backend
    assert "unique_messages(" in backend


def test_manual_reminders_require_zero_actual_replies_and_use_same_two_stages():
    source = read("services/dispatch.py")
    tree = ast.parse(source)
    functions = {x.name: x for x in tree.body if isinstance(x, ast.FunctionDef)}
    assert "queue_manual_reminders" in functions
    body = ast.get_source_segment(source, functions["queue_manual_reminders"])
    for predicate in ("_has_supplier_reply(", '"Reminder 1"', '"Reminder 2"',
                      "custom_ipsol_hold_reminders", "initial_rows", "process_queue"):
        assert predicate in body
    assert '_quota_available(delivery, conf)' in source
    assert 'if not conf.dispatch_enabled:' in source


def test_reference_and_internal_forward_can_be_found_without_manual_search():
    shared = read("public/js/shared.js")
    matching = read("services/matching.py")
    assert "autoSync(frm,\"Opportunity\")" in shared
    assert 'autoSync(frm,"Request for Quotation")' in shared
    assert 'def backfill_document(' in matching
    assert 'def _expand_thread_chains(' in matching
    assert 'on_communication_change' in matching
    assert reference_present("Request for Quotation RFQ-2026-4500010", "4500010")
    assert not reference_present("RFQ-2026-45000101", "4500010")
    assert forwarded_original_sender("Forwarded message\nFrom: buyer@example.com\nTo: crm@ipsol-intl.com", "Fwd: test") == "buyer@example.com"


def test_list_counters_live_without_changing_standard_status():
    matcher = read("services/matching.py")
    assert 'frappe.publish_realtime("ipsol_comms_counter_update"' in matcher
    assert '{"doctype": doctype}' in matcher  # no private document name broadcast
    for file in ("opportunity_list.js", "rfq_list.js"):
        js = read("public/js/" + file)
        assert "ipsol_comms_counter_update" in js
        assert "settings.get_indicator" not in js
        assert "s.get_indicator" not in js
        assert 'custom_unread_emails' in js
    setup = read("setup.py")
    assert '"in_list_view"' in setup


def test_supplier_selection_max_10_countries_plus_10_additional_groups():
    supplier = read("services/suppliers.py")
    rfq = read("public/js/rfq.js")
    assert 'len(groups) > 11' in supplier
    assert 'len(countries) > 260' in supplier
    assert 'countries.length>10' in rfq
    assert 'groups.length>11' in rfq


def test_unmatched_section_precedes_the_scrollable_tiles_and_uses_rfq_references():
    src = read("public/js/shared.js")
    render = src[src.index("async function renderRFQ"):src.index("async function possibleReplies")]
    assert render.index("ipsol-rfq-review") < render.index("ipsol-sup-list")
    assert "(summary.unmatched || []).forEach" in render
    assert "for (const t of shown)" in render
    assert '"Not related"' in render and 'reason: "Not related to this RFQ"' in render
    assert "summary.references.join" in render
    from ipsol_comms.services.reference_rules import rfq_reference_variants
    assert rfq_reference_variants("RFQ-2026-4500014", "RFQ-2026-4500014") == [
        "RFQ-2026-4500014", "4500014"]
