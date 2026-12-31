import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def test_stages(monkeypatch):
    noop = lambda *a, **k: None
    monkeypatch.setitem(sys.modules, "frappe", SimpleNamespace(whitelist=lambda **k: (lambda f: f)))
    monkeypatch.setitem(sys.modules, "frappe.utils", SimpleNamespace(add_days=noop, get_datetime=noop, getdate=noop,
                                                                     now_datetime=noop, nowdate=noop))
    monkeypatch.setitem(sys.modules, "ipsol_comms.services.agent", SimpleNamespace(ask=noop))
    spec = importlib.util.spec_from_file_location("deadlines", ROOT / "services" / "deadlines.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.stage(None) is None and m.stage(100) is None
    assert m.stage(60) == "quotes" and m.stage(24) == "tomorrow"
    assert m.stage(5) == "today" and m.stage(-1) == "overdue"
