import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_figures():
    from ipsol_comms.services.payment_terms import PAYMENT_DOCTYPE, advance_figures
    return PAYMENT_DOCTYPE, advance_figures


def test_advance_figures_and_status():
    _, advance_figures = _load_figures()
    assert advance_figures(10000, 100) == (10000.0, 0.0, 10000.0, "Awaiting Advance")
    assert advance_figures(10000, 30, advance_received=3000) == (3000.0, 7000.0, 7000.0, "Balance Due")
    assert advance_figures(10000, 30, 3000, 7000) == (3000.0, 7000.0, 0.0, "Fully Paid")
    assert advance_figures(10000, 100, advance_received=10000)[3] == "Fully Paid"


def test_each_payment_term_has_its_document():
    mapping, _ = _load_figures()
    assert mapping["LC at Sight"] == mapping["LC Usance"] == "Letter of Credit"
    assert mapping["CAD (D/P at Sight)"] == "CAD Collection"
    assert mapping["100% Advance (TT)"] == mapping["Advance + Balance before Shipment"] == "Advance Payment"
    assert mapping["100% Advance at Material Readiness"] == "Advance Payment"
    assert "100% Advance at Material Readiness" in (ROOT / "setup.py").read_text()
    hooks = (ROOT / "hooks.py").read_text()
    assert "payment_docs.create_for_order" in hooks and "daily_payment_reminders" in hooks
    for name in ("cad_collection", "advance_payment"):
        spec = json.loads((ROOT / f"ipsol_comms/doctype/{name}/{name}.json").read_text())
        fields = {f["fieldname"] for f in spec["fields"]}
        assert {"sales_order", "status", "custom_customer_email_threads", "trade_file"} <= fields
