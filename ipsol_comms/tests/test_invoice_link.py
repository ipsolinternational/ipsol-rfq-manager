import ast
import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    fake = types.ModuleType("frappe")
    fake._ = lambda s: s
    fake.whitelist = lambda *a, **k: (lambda f: f)
    utils = types.ModuleType("frappe.utils")
    utils.flt = lambda v, *a: float(v or 0)
    utils.getdate = lambda v: v
    fake.utils = utils
    saved = {k: sys.modules.get(k) for k in ("frappe", "frappe.utils")}
    sys.modules.update({"frappe": fake, "frappe.utils": utils})
    try:
        spec = importlib.util.spec_from_file_location("invoice_link_t", ROOT / "services/invoice_link.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def test_duplicate_item_matches_by_name():
    m = _load()
    si = [{"name": "a", "item_code": "10100009702", "item_name": "GLASS GAUZE WEIGHT 50 GM/SQM", "qty": 800}]
    so = [{"name": "x", "item_code": "10100009700", "item_name": "Glass gauze  weight 50 GM/SQM", "qty": 800}]
    assert m.match_lines(si, so) == {"a": "x"}


def test_code_first_and_qty_must_fit():
    m = _load()
    so = [{"name": "x", "item_code": "A", "item_name": "Pipe", "qty": 10, "billed_qty": 6},
          {"name": "y", "item_code": "B", "item_name": "Pipe", "qty": 10}]
    assert m.match_lines([{"name": "a", "item_code": "A", "item_name": "Pipe", "qty": 5}], so) == {"a": "y"}
    assert m.match_lines([{"name": "a", "item_code": "A", "item_name": "Pipe", "qty": 4}], so) == {"a": "x"}
    assert m.match_lines([{"name": "a", "item_code": "C", "item_name": "Valve", "qty": 1}], so) == {}


def test_wired_into_forms_and_action_center():
    hooks = (ROOT / "hooks.py").read_text()
    assert '"public/js/sales_invoice.js"' in hooks
    js = (ROOT / "public/js/sales_invoice.js").read_text()
    assert "invoice_link.link_invoice_to_order" in js and "Link to Sales Order" in js
    assert "invoice_link.invoice_candidates" in (ROOT / "public/js/sales_order.js").read_text()
    src = (ROOT / "services/invoice_link.py").read_text()
    for needle in ("update_prevdoc_status", "update_billing_status_in_dn", "Payment Ledger Entry",
                   "so_detail", "dn_detail", "add_comment"):
        assert needle in src
    assert "flt(so.per_delivered) < 100 and" in (ROOT / "services/actions.py").read_text()
