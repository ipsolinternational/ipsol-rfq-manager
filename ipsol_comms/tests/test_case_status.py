import json
from pathlib import Path

from ipsol_comms.services.case_status import (
    EXPIRED, STAGES, comparison_ready, decide, rank_of, stage_rank,
)

ROOT = Path(__file__).resolve().parents[1]
BASE = {"has_owner": True, "has_rfq_no": True, "has_deadline": True, "today": "2026-12-08"}


def status(**facts):
    return decide(dict(BASE, **facts))[1]


def test_status_moves_forward_with_each_document():
    assert decide({"today": "2026-12-08"})[1] == "New Inquiry"
    assert status() == "Under Review"
    assert status(rfqs_submitted=1) == "Under RFQ"
    assert status(rfqs_submitted=1, offers=1) == "Quotations Receiving"
    assert status(rfqs_submitted=1, offers=2, comparison_ready=True) == "Comparison Ready"
    assert status(rfqs_submitted=1, offers=2, comparison_ready=True, awaiting_approval=True) == "Awaiting Approval"
    assert status(rfqs_submitted=1, offers=2, quotes_submitted=1) == "Offer Submitted"
    assert status(quotes_submitted=1, negotiation=True) == "Under Negotiation"
    assert status(quotes_submitted=1, so_submitted=True) == "PO Received (Won)"
    assert status(so_submitted=True, po_submitted=True) == "Purchase Ordered"
    assert status(so_submitted=True, delivered=True) == "Delivered"
    assert status(so_submitted=True, invoiced=True) == "Invoiced"
    assert status(so_submitted=True, invoiced=True, paid=True) == "Closed - Paid"


def test_comparison_needs_offers_and_all_answers_or_deadline():
    assert not comparison_ready([], False)
    assert not comparison_ready([("Awaiting Reply", "Pending"), ("Quotation Received", "Pending")], False)
    assert comparison_ready([("No Quote", "Pending"), ("Quotation Received", "Pending")], False)
    assert comparison_ready([("Awaiting Reply", "Pending")], True)
    assert stage_rank(dict(BASE, rfqs_submitted=1, comparison_ready=True)) == 3  # no offers yet


def test_exits_and_reopen():
    assert status(rfqs_submitted=1, manual_exit="On Hold", manual_exit_rank=3) == "On Hold"
    # a later document reopens the case
    assert status(rfqs_submitted=1, offers=1, manual_exit="On Hold", manual_exit_rank=3) == "Quotations Receiving"
    assert status(quotes_submitted=1, erp_lost=True) == "Lost"
    assert status(quotes_submitted=1, so_submitted=True, erp_lost=True) == "PO Received (Won)"
    assert status(quotes_submitted=1, quote_valid_till="2026-12-01") == "Offer Submitted"
    assert status(quotes_submitted=1, quote_valid_till="2026-12-31") == "Offer Submitted"


def test_rank_of_exit_is_zero():
    assert rank_of("Lost") == 0 and rank_of(STAGES[0]) == 1 and len(STAGES) == 14


def test_phase1_wiring():
    hooks = (ROOT / "hooks.py").read_text()
    for needle in ("protect_case_fields", "on_opportunity_insert", "on_todo_insert",
                   "on_conversation_link", "fill_trade_file", "cases.daily_refresh",
                   "accounting_dimension_doctypes", "from ipsol_comms import __version__ as app_version"):
        assert needle in hooks
    setup = (ROOT / "setup.py").read_text()
    for needle in ("custom_case_status", "IPSOL Case Status Log", "ensure_trade_file_dimension",
                   "Consignee", "Notify Party", "Inter-company Sales - IPSOL", "ensure_case_setup()", "assign_case_numbers_once"):
        assert needle in setup
    tf = json.loads((ROOT / "ipsol_comms/doctype/trade_file/trade_file.json").read_text())
    assert tf["name"] == "Trade File" and tf["naming_rule"] == "By script"
    log = json.loads((ROOT / "ipsol_comms/doctype/ipsol_case_status_log/ipsol_case_status_log.json").read_text())
    assert log["istable"] == 1
    js = (ROOT / "public/js/opportunity.js").read_text()
    assert "set_case_exit" in js and "case_summary" in js and "renderCustomer" in js


def test_case_number_is_the_opportunity_number():
    from ipsol_comms.services.case_status import case_no_from_opportunity
    assert case_no_from_opportunity("CRM-OPP-2026-00120") == "2026-00120"
    assert case_no_from_opportunity("CRM-OPP-2027-00001") == "2027-00001"
