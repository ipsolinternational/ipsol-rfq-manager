import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_phase3_wiring():
    hooks = (ROOT / "hooks.py").read_text()
    for needle in ("so_before_submit", "so_before_validate", "po_on_submit", "daily_lc_reminders",
                   "public/js/sales_order.js", "public/js/letter_of_credit.js"):
        assert needle in hooks
    setup = (ROOT / "setup.py").read_text()
    for needle in ("custom_pi_no", "custom_payment_method", "custom_consignee", "custom_notify_party",
                   "custom_our_bank_account", "custom_bank_contract_no", "IPSOL Proforma Invoice",
                   "ensure_internal_parties", "ensure_phase3()"):
        assert needle in setup
    orders = (ROOT / "services/orders.py").read_text()
    assert 'f"PI-{case_no}"' in orders and "for update" in orders
    assert "make_inter_company_sales_order" in orders and "is_internal_supplier" in orders
    assert "Enter the Customer's PO No." in orders


def test_letter_of_credit_doctype():
    lc = json.loads((ROOT / "ipsol_comms/doctype/letter_of_credit/letter_of_credit.json").read_text())
    names = {f["fieldname"] for f in lc["fields"]}
    for field in ("lc_no", "issuing_bank", "advising_bank", "lc_amount", "tolerance_percent", "expiry_date",
                  "latest_shipment_date", "presentation_days", "consignee", "notify_party", "documents"):
        assert field in names
    assert lc["naming_rule"] == "By script"


def test_print_template_serves_quotation_and_proforma():
    html = (ROOT / "print_formats/quotation.html").read_text()
    assert 'doc.doctype == "Sales Order"' in html and "PROFORMA INVOICE" in html
    assert "Bank Details for Payment" in html and "Your PO No." in html and "Consignee" in html


def test_customer_documents_show_case_conversation():
    hooks = (ROOT / "hooks.py").read_text()
    assert hooks.count("public/js/case_conversation.js") == 2
    setup = (ROOT / "setup.py").read_text()
    assert 'CASE_CONVERSATION_DOCTYPES = ("Sales Order", "Delivery Note", "Sales Invoice")' in setup
    lc = json.loads((ROOT / "ipsol_comms/doctype/letter_of_credit/letter_of_credit.json").read_text())
    assert "custom_customer_email_threads" in {f["fieldname"] for f in lc["fields"]}
    for js in ("sales_order.js", "letter_of_credit.js", "case_conversation.js", "quotation.js"):
        assert "renderCaseConversation" in (ROOT / "public/js" / js).read_text()
    cases = (ROOT / "services/cases.py").read_text()
    assert "def document_pdf(doctype, name)" in cases and '"Letter of Credit", "CAD Collection", "Advance Payment"' in cases
