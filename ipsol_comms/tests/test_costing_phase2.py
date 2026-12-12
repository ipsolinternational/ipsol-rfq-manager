import json
from pathlib import Path

from ipsol_comms.services.costing_calc import compute, margin_flag, next_revision

ROOT = Path(__file__).resolve().parents[1]


def test_landed_cost_margin_and_separate_freight():
    lines = [{"qty": 10, "supplier_rate": 50, "exchange_rate": 1.0},
             {"qty": 5, "supplier_rate": 100, "exchange_rate": 1.0}]
    costs = {"freight_cost": 300, "documentation_cost": 50, "insurance_cost": 100}
    t = compute(lines, costs, charge_freight_separately=True, default_margin=20)
    # insurance spread by value (500 / 500), freight + docs charged separately
    assert [l["extra_cost"] for l in lines] == [50.0, 50.0]
    assert [l["landed_cost"] for l in lines] == [550.0, 550.0]
    assert [l["selling_rate"] for l in lines] == [66.0, 132.0]
    assert t["selling_total"] == 1320.0 and t["freight_charged"] == 350.0
    assert t["offer_total"] == 1670.0 and t["total_cost"] == 1450.0
    assert t["margin_amount"] == 220.0 and t["margin_flag"] == ""


def test_freight_inside_prices_and_currency_conversion():
    lines = [{"qty": 2, "supplier_rate": 100, "exchange_rate": 280.0}]   # USD supplier, PKR quote
    t = compute(lines, {"freight_cost": 4000}, charge_freight_separately=False, default_margin=10)
    assert lines[0]["cost_amount"] == 56000.0 and lines[0]["landed_cost"] == 60000.0
    assert lines[0]["selling_rate"] == 33000.0 and t["freight_charged"] == 0.0
    assert t["offer_total"] == 66000.0


def test_margin_flags_and_custom_freight_charge():
    lines = [{"qty": 1, "supplier_rate": 100, "margin_percent": 5},
             {"qty": 1, "supplier_rate": 100, "margin_percent": 150},
             {"qty": 1, "supplier_rate": 100, "margin_percent": 0}]
    t = compute(lines, {"freight_cost": 100}, charge_freight_separately=True, freight_charged=120)
    assert [l["margin_flag"] for l in lines] == ["Below 10%", "Above 100%", ""]
    assert lines[2]["applied_margin"] == 15.0      # 0 on a line = the sheet's margin
    assert t["flagged_lines"] == 2 and t["freight_charged"] == 120.0
    assert margin_flag(10) == "" and margin_flag(100) == ""


def test_rounding_goes_to_last_line():
    lines = [{"qty": 1, "supplier_rate": 1}, {"qty": 1, "supplier_rate": 1}, {"qty": 1, "supplier_rate": 1}]
    t = compute(lines, {"other_cost": 100}, default_margin=10)
    assert round(sum(l["extra_cost"] for l in lines), 2) == 100.0 and t["extra_cost"] == 100.0


def test_revision_numbers_never_repeat():
    base = "QTN-2026-00120"
    assert next_revision([], base) == 0
    assert next_revision([f"{base}-R00", f"{base}-R03", "QTN-2026-00121-R07", f"{base}-R01-1"], base) == 4


def test_phase2_wiring_and_print_template():
    hooks = (ROOT / "hooks.py").read_text()
    for needle in ("{_QTN}.before_insert", "{_QTN}.before_validate", "quotation.daily_follow_ups",
                   "before_migrate", "print_terms", "Costing Sheet"):
        assert needle in hooks
    setup = (ROOT / "setup.py").read_text()
    for needle in ("IPSOL Quotation Approval", "Quotation Approver", "ahmad.ali@ipsol-intl.com",
                   "custom_freight_amount", "custom_delivery", "fill_opportunity_owners", "Awaiting Approval"):
        assert needle in setup
    cs = json.loads((ROOT / "ipsol_comms/doctype/costing_sheet/costing_sheet.json").read_text())
    offer = json.loads((ROOT / "ipsol_comms/doctype/ipsol_costing_offer/ipsol_costing_offer.json").read_text())
    labels = {f["label"] for f in offer["fields"]}
    assert {"Supplier Name", "Supplier Quoted Incoterm", "Total Price", "Currency"} <= labels
    assert cs["naming_rule"] == "By script"
    html = (ROOT / "print_formats/quotation.html").read_text()
    try:
        import jinja2  # not installed on the CI runner; syntax is checked when available
        jinja2.Environment().parse(html)
    except ImportError:
        assert html.count("{%- if") + html.count("{% if") >= html.count("{% endif") + html.count("{%- endif") - 2
    assert "signature" not in html.replace("valid without signature", "")
    assert "print_totals(doc)" in html and "print_terms(doc)" in html


def test_print_uses_each_company_letter_head():
    html = (ROOT / "print_formats/quotation.html").read_text()
    assert 'id="header-html"' in html and 'id="footer-html"' in html
    assert '"NIKEON" if is_ngt else "IPSOL"' in html and "no_letterhead" in html
    assert 'LETTER_HEADS = {"NGT": "NIKEON", "IPSOL": "IPSOL"}' in (ROOT / "services/quotation.py").read_text()


def test_quotation_shows_opportunity_conversation_and_sends_offer():
    shared = (ROOT / "public/js/shared.js").read_text()
    assert "async function renderCaseConversation(frm)" in shared
    assert "proxy.doc = opp" in shared and "renderCustomer(proxy)" in shared
    assert "cases.document_pdf" in shared and "preset?.attachments" in shared
    qjs = (ROOT / "public/js/quotation.js").read_text()
    assert "renderCaseConversation" in qjs and "Send Offer to Customer" in qjs
    q = (ROOT / "services/quotation.py").read_text()
    assert "def offer_pdf(quotation)" in q and 'print_format="IPSOL Quotation"' in q
