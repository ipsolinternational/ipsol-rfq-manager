import gzip
import importlib.util
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    fake = types.ModuleType("frappe")
    fake.whitelist = lambda *a, **k: (lambda f: f)
    utils = types.ModuleType("frappe.utils")
    utils.now = lambda: "2026-12-11 10:00:00"
    fake.utils = utils
    saved = {k: sys.modules.get(k) for k in ("frappe", "frappe.utils")}
    sys.modules.update({"frappe": fake, "frappe.utils": utils})
    try:
        spec = importlib.util.spec_from_file_location("supimp_t", ROOT / "services/supplier_import.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


CSV = ("supplier_name,website,country,supplier_group,additional_groups\n"
       "Tipvalve  Industrial,http://www.tipvalve.com,China,Process Valves & Spares Suppliers,"
       "Pipe Fittings Suppliers; Flanges Suppliers; Pipe Fittings Suppliers\n"
       ",x,China,Pipes Suppliers,\n"
       "Bad Co,,Narnia,Nope Group,Flanges Suppliers\n")


def test_parse_plain_and_gzip():
    m = _load()
    for content in (CSV.encode(), gzip.compress(CSV.encode())):
        rows = m.parse_rows(content)
        assert len(rows) == 2
        assert rows[0]["supplier_name"] == "Tipvalve Industrial"
        assert rows[0]["additional_groups"] == ["Pipe Fittings Suppliers", "Flanges Suppliers"]


def test_check_reports_unknown_group_and_country():
    m = _load()
    rows = m.parse_rows(CSV.encode())
    groups = {"Process Valves & Spares Suppliers", "Pipe Fittings Suppliers", "Flanges Suppliers"}
    problems = m.check_rows(rows, groups, {"China"})
    assert any("Nope Group" in p for p in problems) and any("Narnia" in p for p in problems)
    assert not any("row 2:" in p for p in problems)


def test_wired():
    spec = json.loads((ROOT / "ipsol_comms/doctype/ipsol_supplier_import/ipsol_supplier_import.json").read_text())
    assert spec["issingle"] == 1 and spec["permissions"][0]["role"] == "System Manager"
    assert "supplier_import.js" in (ROOT / "hooks.py").read_text()
    src = (ROOT / "services/supplier_import.py").read_text()
    assert 'frappe.only_for("System Manager")' in src and 'queue="long"' in src and "db_insert" in src
    assert '"custom_ipsol_verification": "Unverified"' in src
