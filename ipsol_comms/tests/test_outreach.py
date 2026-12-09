import json
from pathlib import Path

from ipsol_comms.services import outreach_logic as logic

ROOT = Path(__file__).resolve().parents[1]


def test_queue_spreads_100_a_day_over_office_hours():
    start, end = 9 * 60, 17 * 60
    sent = 0
    for minute in range(start - 30, end + 30, 5):
        sent += logic.allowance(100, sent, minute, start, end)
        if minute == 13 * 60:
            assert 45 <= sent <= 56          # about half by 1 pm
    assert sent == 100
    assert logic.allowance(100, 0, 8 * 60, start, end) == 0
    assert logic.allowance(100, 0, 17 * 60, start, end) == 0


def test_priority_and_caller_rules():
    assert logic.priority("1000+") == 1 and logic.priority("11-50") == 5 and logic.priority(None) == 6
    rules = [{"caller": "ahmad", "territories": "", "sizes": "1000+"},
             {"caller": "waseem", "territories": "Sindh, Balochistan", "sizes": "501-1000,201-500,51-200"},
             {"caller": "ammar", "territories": "Punjab", "sizes": "501-1000\n201-500"},
             {"caller": "hafiz", "territories": "Punjab", "sizes": "51-200"}]
    assert logic.match_caller(rules, "Sindh", "1000+") == "ahmad"
    assert logic.match_caller(rules, "Sindh", "201-500") == "waseem"
    assert logic.match_caller(rules, "Punjab", "51-200") == "hafiz"
    assert logic.match_caller(rules, "Punjab", "11-50") is None


def test_status_moves():
    assert logic.status_after_call("Visit Email Sent", "No Answer") == "Visit Email Sent"
    assert logic.status_after_call("Visit Email Sent", "Spoke - Follow Up") == "Called"
    assert logic.status_after_call("Called", "Visit Booked") == "Visit Scheduled"
    assert logic.status_after_call("Profile & Data Shared", "Spoke - Follow Up") == "Profile & Data Shared"
    assert logic.status_after_call("Called", "Not Interested") == "Not Interested"
    assert logic.forward("Visit Scheduled", "Visit Email Sent") == "Visit Scheduled"
    assert logic.forward("Not Interested", "Intro Email Sent") == "Not Interested"
    assert logic.forward("Not Interested", "Inquiry Received") == "Inquiry Received"


def test_incoming_classification_ignores_our_quoted_email():
    quoted = "Thanks, please call me\nOn Mon, 9 Dec 2026 Ahmad Ali wrote:\n> reply unsubscribe ... inquiry"
    assert logic.classify_incoming("x@engro.com", "Re: IPSOL International: request", quoted) == "reply"
    assert logic.classify_incoming("x@engro.com", "RE: IPSOL International", "Please unsubscribe me") == "unsubscribe"
    assert logic.classify_incoming("x@engro.com", "Re: IPSOL", "We are not interested.") == "not_interested"
    assert logic.classify_incoming("x@engro.com", "RFQ 4500123 gate valves", "Please quote") == "inquiry"
    assert logic.classify_incoming("MAILER-DAEMON@mx.com", "Undeliverable: IPSOL", "x") == "bounce"
    assert logic.bounced_addresses("could not deliver to Ali@Plant.com.pk") == ["ali@plant.com.pk"]
    assert logic.domain_of("https://www.ffc.com.pk/about") == "ffc.com.pk"


def test_doctypes_and_hooks():
    acc = json.loads((ROOT / "ipsol_comms" / "doctype" / "outreach_account" / "outreach_account.json").read_text())
    status = next(f for f in acc["fields"] if f["fieldname"] == "status")
    assert status["options"].split("\n") == list(logic.STATUSES)
    call = json.loads((ROOT / "ipsol_comms" / "doctype" / "ipsol_outreach_call" / "ipsol_outreach_call.json").read_text())
    outcome = next(f for f in call["fields"] if f["fieldname"] == "outcome")
    assert outcome["options"].split("\n") == list(logic.CALL_OUTCOMES)
    hooks = (ROOT / "hooks.py").read_text()
    assert "ipsol_comms.services.outreach.send_due" in hooks
    assert "ipsol_comms.services.outreach.on_communication" in hooks
    js = (ROOT / "public" / "js" / "outreach_account.js").read_text()
    for outcome_name in logic.CALL_OUTCOMES:
        assert f'"{outcome_name}"' in js
    setup = (ROOT / "setup.py").read_text()
    for subject_start in ('"IPSOL International:',):
        assert setup.count(subject_start) == 3     # subjects start with IPSOL (reply is not read as an inquiry)


def test_outlook_style_quote_and_remove_reply():
    outlook = "Please call me on Monday. From: Ahmad Ali Khan Sent: 09 December 2026 To: x Subject: IPSOL ... reply REMOVE ... inquiry"
    assert logic.classify_incoming("x@ffc.com.pk", "RE: IPSOL International", outlook) == "reply"
    assert logic.classify_incoming("x@ffc.com.pk", "RE: IPSOL International", "REMOVE") == "unsubscribe"
    assert logic.classify_incoming("x@ffc.com.pk", "RE: IPSOL International", "Remove\nthanks") == "unsubscribe"
    assert logic.classify_incoming("x@ffc.com.pk", "RE: IPSOL International", "We will remove the old valves next month") == "reply"


def test_bulk_supplier_quotations_and_costing_details():
    suppliers = (ROOT / "services" / "suppliers.py").read_text()
    assert "def create_quotations(rfq, suppliers=None):" in suppliers
    assert 'if status == "Quotation Received" and frappe.utils.cint(create_quotation):' in suppliers
    conv = (ROOT / "services" / "conversations.py").read_text()
    assert "_is_email_decoration(row)" in conv
    js = (ROOT / "public" / "js" / "shared.js").read_text()
    assert "Mark quotation received" in js and "suppliers.create_quotations" in js
    assert "Offer received · create Supplier Quotation" not in js
    costing = (ROOT / "services" / "costing.py").read_text()
    assert "fill_line_details(doc)" in costing
    line = json.loads((ROOT / "ipsol_comms" / "doctype" / "ipsol_costing_line" / "ipsol_costing_line.json").read_text())
    uom = next(f for f in line["fields"] if f["fieldname"] == "uom")
    assert uom["fetch_from"] == "item_code.stock_uom"


def test_list_order_follows_chosen_sort():
    src = (ROOT / "services" / "personal_list.py").read_text()
    assert "Case().when(unread > 0" not in src
    assert "query.orderby(primary, order=direction).orderby(allowed.name, order=direction)" in src


def test_buying_documents_use_item_stock_unit():
    hooks = (ROOT / "hooks.py").read_text()
    assert hooks.count("ipsol_comms.services.item_units.fix_units") == 3
    src = (ROOT / "services" / "item_units.py").read_text()
    assert "row.stock_uom = stock_uom" in src and "uom, factor = stock_uom, 1.0" in src


def test_rfq_template_by_company():
    src = (ROOT / "services" / "dispatch.py").read_text()
    assert 'RFQ_TEMPLATES = {"IPSOL": "IPSOL - Supplier RFQ", "NGT": "NIKEON - Supplier RFQ"}' in src
    assert "set_company_template(doc)" in src
    js = (ROOT / "public" / "js" / "rfq.js").read_text()
    assert 'frm.set_value("email_template", tpl)' in js
