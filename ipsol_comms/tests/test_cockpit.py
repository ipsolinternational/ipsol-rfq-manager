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
