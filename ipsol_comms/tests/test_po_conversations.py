import importlib.util
import re
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def _load(monkeypatch):
    noop = lambda *a, **k: None
    monkeypatch.setitem(sys.modules, "frappe", SimpleNamespace(whitelist=lambda **k: (lambda f: f)))
    monkeypatch.setitem(sys.modules, "frappe.utils", SimpleNamespace(add_days=noop, get_datetime=noop,
                                                                     now_datetime=noop, strip_html=lambda x: x))

    def addr_list(value):
        return [x.strip().lower() for x in re.split(r"[,;\s]+", value or "") if "@" in x]

    common = SimpleNamespace(addr_list=addr_list, email_company=noop, unique_messages=lambda s: s,
                             is_internal=lambda a: str(a or "").lower().endswith(("@ipsol-intl.com", "@ngt-fzco.ae")))
    monkeypatch.setitem(sys.modules, "ipsol_comms.services.common", common)
    spec = importlib.util.spec_from_file_location("poc", ROOT / "services" / "po_conversations.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_match_keys(monkeypatch):
    m = _load(monkeypatch)
    keys = m.match_keys("syed.imran@jcvalves.ae, x@gmail.com, proc@ipsol-intl.com")
    assert ("dom", "jcvalves.ae") in keys and ("addr", "x@gmail.com") in keys
    assert ("dom", "gmail.com") not in keys and not any("ipsol-intl" in v for _, v in keys)


def test_references_whole_token(monkeypatch):
    m = _load(monkeypatch)
    text = "Re: OA for PO No. PUR-ORD-2026-00026 / your ref QTE067898"
    assert m.references_in(text, ["PUR-ORD-2026-00026"]) == ["PUR-ORD-2026-00026"]
    assert m.references_in(text, ["PUR-ORD-2026-0002"]) == []      # no partial number match
    assert m.references_in(text, ["QTE067898", "R02"]) == ["QTE067898"]   # short refs ignored


def test_supplier_reference_first_token(monkeypatch):
    m = _load(monkeypatch)
    po = SimpleNamespace(name="PUR-ORD-2026-00026", get=lambda k: "QTE067898 \u2013 Revision R02")
    assert m._po_references(po) == ["PUR-ORD-2026-00026", "QTE067898"]


def test_po_tab_declared():
    setup = (ROOT / "setup.py").read_text()
    assert "custom_ipsol_po_conv_tab" in setup and "custom_ipsol_po_threads" in setup
    hooks = (ROOT / "hooks.py").read_text()
    assert "po_conversations.on_communication" in hooks and "public/js/purchase_order.js" in hooks
    assert '"Purchase Order"' in (ROOT / "services" / "common.py").read_text()
