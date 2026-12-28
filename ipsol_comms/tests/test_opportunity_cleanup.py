import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "services" / "opportunity_cleanup.py").read_text()


def _const(name):
    for node in ast.parse(SRC).body:
        if isinstance(node, ast.Assign) and node.targets[0].id == name:
            return ast.literal_eval(node.value)
    raise AssertionError(name)


def test_owned_documents_deleted_in_link_order():
    owned = _const("OWNED")
    # a quotation points at its costing sheet; costing sheets and quotations point at supplier
    # quotations; supplier quotations point at the RFQ: delete in that order
    assert owned.index("Quotation") < owned.index("Costing Sheet") < owned.index("Supplier Quotation") \
        < owned.index("Request for Quotation")


def test_accounting_documents_block_the_delete():
    blocking = _const("BLOCKING")
    for dt in ("Sales Order", "Purchase Order", "Sales Invoice", "Purchase Invoice", "Payment Entry",
               "Journal Entry", "Delivery Note", "Indent Order"):
        assert dt in blocking
    assert not set(blocking) & set(_const("OWNED"))
    assert "GL Entry" in SRC and '"is_cancelled": 0' in SRC


def test_hook_and_button_registered():
    hooks = (ROOT / "hooks.py").read_text()
    assert '"on_trash": "ipsol_comms.services.opportunity_cleanup.on_trash"' in hooks
    js = (ROOT / "public" / "js" / "opportunity.js").read_text()
    assert "opportunity_cleanup.deletion_preview" in js and "frappe.client.delete" in js


def test_link_existing_quotation_tool():
    cases = (ROOT / "services" / "cases.py").read_text()
    assert "def link_quotation(opportunity, quotation)" in cases
    assert 'db_set("status", "Quotation"' in cases
    js = (ROOT / "public" / "js" / "opportunity.js").read_text()
    assert "cases.link_quotation" in js
