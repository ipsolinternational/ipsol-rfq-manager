import importlib, sys, types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _mod():
    return importlib.import_module("ipsol_comms.services.cockpit_calc")


def test_trading_next_stage_and_close():
    m = _mod()
    f = {"items": 3, "customer": "FFC", "rfqs_sent": 1, "offers": 2, "acceptable": 1}
    r = m.stages("Trading", f)
    assert r["next"]["key"] == "costing" and not r["ready_to_close"]
    full = {k: True for k in ("items", "customer", "rfqs_sent", "offers", "acceptable", "costing", "quotation_submitted",
            "so_submitted", "po_submitted", "forwarder", "shipped", "docs_complete", "invoiced", "received", "suppliers_paid")}
    assert m.stages("Trading", full)["ready_to_close"]


def test_indent_flow_commission_steps():
    m = _mod()
    f = {"items": 1, "customer": "X", "rfqs_sent": 1, "offers": 1, "acceptable": 1, "quotation_submitted": 1,
         "indent_orders": 1, "indent_shipped": 1, "indent_customer_paid": 1}
    r = m.stages("Indent", f)
    assert r["next"]["key"] == "commission_inv"
    assert [s["key"] for s in r["stages"]][-2:] == ["commission_inv", "commission_rcv"]


def test_cockpit_wired():
    setup = (ROOT / "setup.py").read_text()
    assert "custom_cockpit_tab" in setup and "custom_cockpit_view" in setup
    assert "public/js/opportunity_cockpit.js" in (ROOT / "hooks.py").read_text()


def test_local_ipsol_flow_uses_delivery_note():
    m = _mod()
    base = {"items": 1, "customer": "X", "rfqs_sent": 1, "offers": 1, "acceptable": 1, "costing": 1,
            "quotation_submitted": 1, "so_submitted": 1, "po_submitted": 1, "local": True}
    keys = [s["key"] for s in m.stages("Trading", base)["stages"]]
    assert "dn" in keys and "grn" in keys and "freight" not in keys
    assert m.stages("Trading", base)["next"]["key"] == "dn"
    assert m.stages("Trading", dict(base, dn=1))["next"]["key"] == "grn"


def test_sign_stamp_on_every_shipping_and_bank_print():
    for fn in ("commercial_invoice", "packing_list", "bl_instruction", "awb_instruction", "bank_collection",
               "bank_lc_presentation", "delivery_note"):
        s = (ROOT / "print_formats" / f"{fn}.html").read_text()
        assert 'class="sig"' in s and "doc_signatory(doc.company)" in s and "stamp" in s, fn
    sh = (ROOT / "services/shipping.py").read_text()
    assert 'DEFAULT_SIGNATORY = "Syed Muhammad Wasi Nauman"' in sh and "def cipl_pdf" in sh
    hooks = (ROOT / "hooks.py").read_text()
    assert "shipping.doc_signatory" in hooks
    setup = (ROOT / "setup.py").read_text()
    assert '("IPSOL Delivery Note", "Delivery Note", "delivery_note.html")' in setup
    assert "custom_received_copy" in setup and "Local Delivery" in setup and "Cheque against Delivery" in setup


def test_transport_document_named_by_mode():
    src = (ROOT / "services/case_logistics.py").read_text()
    assert '"Air": "Air Waybill (AWB)"' in src and '"Sea": "Bill of Lading (BL)"' in src
    import json
    spec = json.loads((ROOT / "ipsol_comms/doctype/ipsol_shipment_document/ipsol_shipment_document.json").read_text())
    opts = [f for f in spec["fields"] if f["fieldname"] == "document"][0]["options"]
    assert "Air Waybill (AWB)" in opts and "Bill of Lading / AWB" in opts   # old rows stay valid


def test_after_migrate_runs_every_step_independently():
    s = (ROOT / "setup.py").read_text()
    body = s[s.index("def after_migrate():"):s.index("def repair_setup")]
    assert "run_setup_steps()" in body
    for step in ("ensure_fields", "order_rfq_conversation_tab", "ensure_phase3", "ensure_phase4", "ensure_phase5"):
        assert f'"{step}"' in s[s.index("AFTER_MIGRATE_STEPS"):s.index("def run_setup_steps")]
    assert 'frappe.only_for("System Manager")' in s



def test_case_shows_own_company_only():
    import ast
    src = (ROOT / "services" / "case_orders.py").read_text()
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "own_company_only")
    ns = {}
    exec(compile(ast.Module([fn], []), "case_orders", "exec"), ns)
    rows = [{"name": "SO-N", "company": "NIKEON"}, {"name": "SO-I", "company": "IPSOL"}]
    assert [r["name"] for r in ns["own_company_only"](rows, "IPSOL")] == ["SO-I"]
    assert len(ns["own_company_only"](rows, None)) == 2


def test_case_profit_in_deal_currency():
    import ast
    src = (ROOT / "services" / "case_accounts.py").read_text()
    fns = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in ("deal_currency", "to_deal")]
    ns = {"flt": lambda v, p=None: round(float(v or 0), p) if p is not None else float(v or 0)}
    exec(compile(ast.Module(fns, []), "case_accounts", "exec"), ns)
    sos = [{"company": "NIKEON", "currency": "USD", "conversion_rate": 3.6725, "docstatus": 1}]
    assert ns["deal_currency"]("NIKEON", sos) == ("USD", 3.6725)
    assert ns["to_deal"]({"transaction_currency": "USD", "net_tx": 100, "net": 367.25}, "USD", 3.6725) == 100
    assert round(ns["to_deal"]({"transaction_currency": "AED", "net_tx": 367.25, "net": 367.25}, "USD", 3.6725), 2) == 100
