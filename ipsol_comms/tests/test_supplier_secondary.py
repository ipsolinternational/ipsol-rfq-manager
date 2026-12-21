import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(mod, rel):
    fake = types.ModuleType("frappe")
    fake.whitelist = lambda *a, **k: (lambda f: f)
    fake.utils = types.SimpleNamespace(validate_email_address=lambda *a, **k: True, now=lambda: "now", cint=int)
    sys.modules["frappe"] = fake
    sys.modules["frappe.utils"] = fake.utils
    common = types.ModuleType("ipsol_comms.services.common")
    common.safe_scope = lambda *a, **k: None
    sys.modules.setdefault("ipsol_comms", types.ModuleType("ipsol_comms"))
    sys.modules.setdefault("ipsol_comms.services", types.ModuleType("ipsol_comms.services"))
    sys.modules["ipsol_comms.services.common"] = common
    if "ipsol_comms.services.regions" not in sys.modules:
        rs = importlib.util.spec_from_file_location("ipsol_comms.services.regions", ROOT / "services/regions.py")
        rm = importlib.util.module_from_spec(rs)
        rs.loader.exec_module(rm)
        sys.modules["ipsol_comms.services.regions"] = rm
    spec = importlib.util.spec_from_file_location(mod, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_fields_lead_and_fill_from_table():
    m = _load("sup_t", "services/suppliers.py")
    f, t = m.merge_secondary("Flanges", ["Pipes", "", "Flanges", "Pipes", None], [], [])
    assert f == ["Pipes", "", "", "", ""] and t == ["Pipes"]
    f, t = m.merge_secondary("Flanges", [None] * 5, [], ["A", "B", "C", "D", "E", "F"])
    assert f == ["A", "B", "C", "D", "E"] and t == ["A", "B", "C", "D", "E", "F"]
    f, t = m.merge_secondary("P", ["A", "", "", "", ""], ["A", "B", "", "", ""], ["A", "B", "Z"])
    assert t == ["A", "Z"] and f[:2] == ["A", "Z"]


def test_lookup_clean_row_and_domain():
    m = _load("look_t", "services/supplier_lookup.py")
    assert m.domain_of("https://www.Acme.com/contact") == "acme.com"
    row, p = m.clean_row({"supplier_name": " Acme  Co ", "email": "Sales@Acme.com", "primary_group": "G1",
                          "secondary_groups": ["G1", "G2", "X", "G2"], "country": "China", "website": "acme.com"},
                         {"G1", "G2"}, {"China"})
    assert p is None and row["secondary"] == ["G2"] and row["email"] == "sales@acme.com"
    assert m.clean_row({"supplier_name": "A", "email": "", "primary_group": "G1"}, {"G1"}, set())[1]


def test_import_reads_secondary_columns_and_email():
    m = _load("imp_t", "services/supplier_import.py")
    csv = ("supplier_name,website,country,primary_group,secondary_group_1,secondary_group_2,email\n"
           "Acme,acme.com,China,Flanges Suppliers,Pipes Suppliers,,Sales@acme.com\n")
    r = m.parse_rows(csv.encode())[0]
    assert r["supplier_group"] == "Flanges Suppliers" and r["additional_groups"] == ["Pipes Suppliers"]
    assert r["email"] == "sales@acme.com"


def test_apollo_candidates_round_trip():
    m = _load("look_t2", "services/supplier_lookup.py")
    lines = m.candidate_lines([{"supplier_name": "Acme  Co", "website": "acme.cn", "country": "China",
                                "primary_group": "Pipes Suppliers", "secondary_groups": ["Flanges Suppliers"]},
                               {"supplier_name": "No site", "website": ""}])
    assert lines == ["Acme Co | acme.cn | China | Pipes Suppliers; Flanges Suppliers"]
    r = m.parse_candidates("\n".join(lines))[0]
    assert r["primary_group"] == "Pipes Suppliers" and r["secondary_groups"] == ["Flanges Suppliers"]


def _regions():
    spec = importlib.util.spec_from_file_location("ipsol_comms.services.regions", ROOT / "services/regions.py")
    r = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(r)
    sys.modules["ipsol_comms.services.regions"] = r
    return r


def test_regions_cover_every_country_once():
    r = _regions()
    allc = [c for v in r.SUBREGIONS.values() for c in v]
    assert len(allc) == len(set(allc)) and len(allc) >= 240
    assert set(r.countries_of("Whole World")) == set(allc)
    assert "Japan" in r.countries_of("Asia (all, incl. Middle East)") and "Saudi Arabia" in r.countries_of("Asia (all, incl. Middle East)")
    assert r.countries_of("China only") == ["China", "Hong Kong"]


def test_regions_expand_and_dedupe():
    _regions()
    m = _load("sup_r", "services/suppliers.py")
    c = m.region_countries(["China only", "Asia - East (China, Japan, Korea)"], ["Pakistan", "China"])
    assert c[0] == "China" and c.count("China") == 1 and "Japan" in c and c[-1] == "Pakistan"
    assert "United States" in m.region_countries(["North America (USA, Canada, Mexico)"])


def test_max_three_regions():
    import pytest
    _regions()
    m = _load("sup_r3", "services/suppliers.py")
    m.frappe.throw = lambda msg, *a: (_ for _ in ()).throw(ValueError(msg))
    with pytest.raises(ValueError):
        m.region_countries(["Europe (all)", "China only", "Americas (all)", "Turkey only"])
    assert "Germany" in m.region_countries(["Europe (all)", "China only", "Americas (all)"])
