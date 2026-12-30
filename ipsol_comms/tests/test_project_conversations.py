import importlib.util
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def _load(monkeypatch):
    noop = lambda *a, **k: None
    monkeypatch.setitem(sys.modules, "frappe", SimpleNamespace(whitelist=lambda **k: (lambda f: f)))
    monkeypatch.setitem(sys.modules, "frappe.utils", SimpleNamespace(add_days=noop, cint=int, get_datetime=noop,
                                                                     now_datetime=noop, strip_html=lambda x: x))

    def addr_list(value):
        return [x.strip().lower() for x in re.split(r"[,;\s]+", value or "") if "@" in x]

    common = SimpleNamespace(addr_list=addr_list, email_company=noop, unique_messages=lambda s: s,
                             is_internal=lambda a: str(a or "").lower().endswith(("@ipsol-intl.com", "@ngt-fzco.ae")))
    monkeypatch.setitem(sys.modules, "ipsol_comms.services.common", common)
    spec = importlib.util.spec_from_file_location("pc", ROOT / "services" / "project_conversations.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_match_keys_domain_and_generic(monkeypatch):
    pc = _load(monkeypatch)
    keys = pc.match_keys("Vendor@PARCO.com.pk, buyer@gmail.com, sales@ipsol-intl.com")
    assert ("addr", "vendor@parco.com.pk") in keys and ("dom", "parco.com.pk") in keys
    assert ("addr", "buyer@gmail.com") in keys and ("dom", "gmail.com") not in keys
    assert not any(v.endswith("ipsol-intl.com") for _, v in keys)


def test_auto_status_rules(monkeypatch):
    pc = _load(monkeypatch)
    assert pc.auto_status("Not Contacted", 0, False) == "Not Contacted"
    assert pc.auto_status("Not Contacted", 0, True) == "Awaiting Reply"
    assert pc.auto_status("Awaiting Reply", 1, True, ["Thank you, noted."]) == "Replied"
    assert pc.auto_status("Awaiting Reply", 1, True, ["Please fill out the attached vendor registration form"]) \
        == "Documents Requested"
    assert pc.auto_status("Documents Requested", 2, True, ["ok"]) == "Documents Requested"
    assert pc.auto_status("Registered", 0, False) == "Registered"
    assert pc.auto_status("Rejected", 3, True, ["registration form"]) == "Rejected"


def test_label_strips_prefix(monkeypatch):
    pc = _load(monkeypatch)
    assert pc._label("Vendor registration – PARCO / PARCO Gunvor") == "PARCO / PARCO Gunvor"
    assert pc._label("C. Vendor Registrations at Buyer Portals") == "C. Vendor Registrations at Buyer Portals"


def test_project_tab_and_task_fields_declared():
    setup = (ROOT / "setup.py").read_text()
    for field in ("custom_ipsol_email", "custom_ipsol_conv_status", "custom_ipsol_conv_tab", "custom_ipsol_company_threads"):
        assert field in setup
    hooks = (ROOT / "hooks.py").read_text()
    assert "project_conversations.on_communication" in hooks and '"Project": "public/js/project.js"' in hooks
