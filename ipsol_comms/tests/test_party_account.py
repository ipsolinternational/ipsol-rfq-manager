import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_party_account_hooked_on_orders_and_invoices():
    hooks = (ROOT / "hooks.py").read_text()
    assert '_PARTY_ACC = "ipsol_comms.services.accounting.set_party_account"' in hooks
    for doctype in ("Sales Order", "Purchase Order", "Sales Invoice", "Purchase Invoice"):
        line = next(l for l in hooks.splitlines() if l.strip().startswith(f'"{doctype}": dict('))
        assert "_PARTY_ACC" in line, doctype


def test_workflow_has_single_send_for_approval():
    src = (ROOT / "setup.py").read_text()
    assert '"allowed": "Sales Manager"},\n    ]' not in src
    assert "_dedupe_workflow_actions" in src
    ast.parse(src)


def test_costing_sheet_takes_company_and_lines_from_case():
    src = (ROOT / "services" / "costing.py").read_text()
    assert 'doc.company = opp.get("company") or doc.company' in src
    assert "def prepare_new(doc)" in src and "_lines_from_opportunity(doc)" in src
    ctrl = (ROOT / "ipsol_comms" / "doctype" / "costing_sheet" / "costing_sheet.py").read_text()
    assert "costing.prepare_new(self)" in ctrl


def test_quotation_rfq_date_from_opportunity():
    src = (ROOT / "services" / "quotation.py").read_text()
    assert 'doc.custom_customer_ref_date = frappe.db.get_value("Opportunity", doc.opportunity, "transaction_date")' in src


def test_letter_head_footer_hidden_on_screen():
    for p in (ROOT / "print_formats").glob("*.html"):
        s = p.read_text()
        if 'id="footer-html"' in s:
            assert "#footer-html.visible-pdf { display: none !important; }" in s, p.name


def test_long_description_split_into_rows():
    from ipsol_comms.services.print_utils import description_chunks, description_lines
    assert description_lines("<p>A &amp; B</p><div>C<br>D</div>") == ["A & B", "C", "D"]
    chunks = description_chunks("".join(f"<p>spec line {i} with some words</p>" for i in range(60)))
    assert len(chunks) > 2 and sum(len(c) for c in chunks) == 60
    assert description_chunks("") == [[]]


def test_source_offer_fields_and_hooks():
    import json
    cs = json.loads((ROOT / "ipsol_comms" / "doctype" / "costing_sheet" / "costing_sheet.json").read_text())
    names = [f["fieldname"] for f in cs["fields"]]
    assert names.index("source_supplier_quotation") == names.index("default_margin_percent") + 1
    setup = (ROOT / "setup.py").read_text()
    for needle in ('("Quotation", "custom_source_supplier_quotation"', '("Sales Order", "custom_source_supplier"'):
        assert needle in setup
    costing = (ROOT / "services" / "costing.py").read_text()
    assert "def apply_source_offer(doc)" in costing and "def sync_quotation_source(qtn)" in costing
    assert "sync_quotation_source(doc)" in (ROOT / "services" / "quotation.py").read_text()


def test_payment_term_text():
    from ipsol_comms.services.payment_terms import PAYMENT_TEXT, payment_text
    assert payment_text("LC at Sight", "As agreed") == PAYMENT_TEXT["LC at Sight"]
    assert payment_text("CAD (D/P at Sight)", PAYMENT_TEXT["LC at Sight"]) == PAYMENT_TEXT["CAD (D/P at Sight)"]
    assert payment_text("LC at Sight", "50% by TT, 50% LC") == "50% by TT, 50% LC"   # typed by hand: kept
    assert payment_text(None, "As agreed") == "As agreed"
    setup = (ROOT / "setup.py").read_text()
    for term in PAYMENT_TEXT:
        assert term in setup, term              # one shared PAYMENT_METHODS list ...
    assert setup.count("PAYMENT_METHODS") >= 4  # ... used on Quotation, Sales Order and Purchase Order


def test_header_uses_letter_head_class():
    for p in (ROOT / "print_formats").glob("*.html"):
        s = p.read_text()
        if 'id="header-html"' in s:
            assert '<div class="lh letter-head">' in s, p.name


def test_opportunity_list_newest_inquiry_first():
    src = (ROOT / "setup.py").read_text()
    assert "def ensure_opportunity_sort()" in src and '("sort_field", "creation")' in src
    assert "ensure_opportunity_sort):" in src
