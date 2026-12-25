import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _m():
    sys.modules["frappe"] = types.ModuleType("frappe")
    spec = importlib.util.spec_from_file_location("conf_t", ROOT / "services/confidentiality.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_terms_catch_name_domain_and_reference():
    m = _m()
    t = m.customer_terms("Izhar Engineering (Private) Limited", None, ["muhammad.naeem@izharengineering.com"],
                         ["IEBD-1770"])
    assert "izhar" in t and "izharengineering" in t and "iebd1770" in t
    assert m.find_terms("BFWP-TURB-IEBD1770-01 package", t) == ["iebd1770"]
    assert m.find_terms("Spares (IEBD-1770)", t) == ["iebd1770"]
    assert m.find_terms("Steam turbine driven BFW pump package, per specification", t) == []


def test_generic_words_and_material_grades_do_not_block():
    m = _m()
    t = m.customer_terms("Heavy Mechanical Complex", None, ["procurement@hmc.com.pk"], ["Budgetary (email 21-12-2026)"])
    assert "heavy" not in t and "hmc" in t
    assert m.find_terms("Plate 25 mm SAE 1070, MTC required", t) == []
    t2 = m.customer_terms("Descon Engineering Limited", None, ["Riaz.Khanzada@descon.com"], ["DEL-0018869"])
    assert m.find_terms("Spiral wound gasket 2 inch", t2) == [] and m.find_terms("for Descon project", t2) == ["descon"]
