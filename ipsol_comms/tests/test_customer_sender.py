import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def test_pick_customer_sender(monkeypatch):
    monkeypatch.setitem(sys.modules, "frappe", SimpleNamespace(whitelist=lambda **k: (lambda f: f)))
    src = (ROOT / "services" / "common.py").read_text()
    start = src.index("CUSTOMER_SENDER_PERSONAL =")
    end = src.index("def _case_of")
    ns = {}
    exec(src[start:end], ns)
    pick = ns["pick_customer_sender"]
    assert pick(["Ahmad.Ali@ipsol-intl.com, sales@ipsol-intl.com"]) == "ahmad.ali@ipsol-intl.com"
    assert pick(["sales@ngt-fzco.ae"]) == "sales@ipsol-intl.com"
    assert pick(["info@ipsol-intl.com", None]) == "sales@ipsol-intl.com"
    assert pick([]) == "sales@ipsol-intl.com"
    assert pick(["ahmad.ali@ipsol-intl.com"], pakistani=False) == "sales@ngt-fzco.ae"
    assert pick(["sales@ipsol-intl.com"], pakistani=False) == "sales@ngt-fzco.ae"
    assert "sales@ngt-fzco.ae" in ns["CUSTOMER_SENDER_BLOCKED"]
