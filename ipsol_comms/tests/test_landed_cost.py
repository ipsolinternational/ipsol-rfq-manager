import json
from pathlib import Path

from ipsol_comms.services import landed_logic as logic

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = {"bank_rate": 280, "fx_buffer": 2, "insurance_percent": 0, "landing_percent": 1, "sales_tax": 18,
            "value_addition_tax": 3, "it_rates": {"I": 1, "II": 3.5, "III": 6},
            "acd_slabs": [(0, 0), (20, 2), (25, 4)], "contingency_percent": 2, "default_margin": 15,
            "margin_floor": 8, "input_tax_recoverable": 1, "customer_gst": 18}


def test_worked_example_matches_the_design_doc():
    line = {"qty": 1, "rate_foreign": 10000, "customs_duty": 20, "additional_customs_duty": None,
            "regulatory_duty": 0, "federal_excise_duty": 0, "sales_tax": None, "income_tax_part": "III",
            "margin_percent": None}
    charges = [{"basis": "Fixed", "rate": 135000}, {"basis": "% of CIF", "rate": 0.5}]
    t = logic.compute([line], charges, SETTINGS)
    assert round(t["cif_pkr"]) == 2856000 and round(t["assessable_value"]) == 2884560
    assert round(t["customs_duty_amount"]) == 576912 and round(t["acd_amount"]) == 57691
    assert round(t["sales_tax_amount"]) == 633449 and round(t["vat_amount"]) == 105575
    assert round(t["income_tax_amount"]) == 255491 and round(t["contingency"]) == 77907
    assert round(t["landed_cost"]) == 3973282
    assert line["selling_rate"] == 4569275          # rounded up to the next rupee
    assert round(t["gst"]) == 822470 and t["below_floor"] == 0
    assert round(t["cash_at_port"]) == 1629119


def test_floor_flag_acd_slabs_and_allocation():
    a = {"qty": 2, "rate_foreign": 100, "customs_duty": 30, "additional_customs_duty": None, "weight_kg": 10,
         "margin_percent": 5}
    b = {"qty": 1, "rate_foreign": 100, "customs_duty": 10, "additional_customs_duty": 1, "weight_kg": 30}
    t = logic.compute([a, b], [{"basis": "Per Kg", "rate": 100, "quantity": 40, "allocate_by": "Weight"}],
                      SETTINGS)
    assert a["additional_customs_duty_used"] == 4 and b["additional_customs_duty_used"] == 1
    assert round(a["charges"]) == 1000 and round(b["charges"]) == 3000
    assert a["below_floor"] == 1 and b["below_floor"] == 0 and t["below_floor"] == 1


def test_tax_not_recoverable_is_cost():
    line = {"qty": 1, "rate_foreign": 100, "customs_duty": 0}
    base = logic.compute([dict(line)], [], SETTINGS)["landed_cost"]
    worse = logic.compute([dict(line)], [], dict(SETTINGS, input_tax_recoverable=0))["landed_cost"]
    assert worse > base * 1.15


def test_doctypes_exist():
    root = ROOT / "ipsol_comms" / "doctype"
    names = {json.loads(p.read_text())["name"] for p in root.rglob("*.json")}
    assert {"PCT Code", "Landed Cost Settings", "Landed Cost Template", "Landed Cost Charge",
            "Landed Cost Sheet", "Landed Cost Line"} <= names


def test_hs_and_rate_file_parsing():
    rows = logic.hs_rows([{"hS_CODE": "8481.8090", "description": "Valves, other"}, {"hS_CODE": "12"}])
    assert rows == [("8481.8090", "Valves, other")]
    recs = logic.rate_rows([["HS Code", "CD", "ACD", "RD", "Part"], ["84818090", "20%", "2", "0", "Part III"],
                            ["bad", 1, 1, 1, "I"]])
    assert recs == [{"hs": "84818090", "customs_duty": 20.0, "additional_customs_duty": 2.0,
                     "regulatory_duty": 0.0, "income_tax_part": "III", "acd_from_slab": 0}]
    assert logic._norm_code("84818090") == "8481.8090"
    assert logic.parse_slabs("0:0\n20 : 2\n25:4%") == [(0, 0), (20, 2), (25, 4)]
    source = (ROOT / "services" / "landed_cost.py").read_text()
    assert "custom_landed_cost_sheet" in source and "def from_costing" in source


TARIFF_SAMPLE = """84.79 Machines and mechanical appliances having individual functions
- - Other:
8479.8910 - - - Eyeleting, fastening and thread sucking machines 0
8479.8920 - - - Automatic machines for attaching rivets, metal buttons,
eyelets etc on garments.
0
8479.8960
- - - Flat/Conical base silos for grain storage
0
- - Parts:
8479.9010 - - - Of machines of heading 8479.2000, 8479.6000,
8479.8210, 8479.8230 & 8479. 8290
0
8479.9090 - - - Other 0
8525.6070 - - - Modems 10
7304.1900 - - Other 20"""


def test_tariff_text_parser():
    rows = {c: (d, r) for c, d, r in logic.parse_tariff_text(TARIFF_SAMPLE)}
    assert rows["8479.8910"] == ("Eyeleting, fastening and thread sucking machines", 0.0)
    assert rows["8479.8920"][0].endswith("eyelets etc on garments.") and rows["8479.8920"][1] == 0.0
    assert rows["8479.8960"][0].startswith("Flat/Conical base silos")
    assert rows["8479.9010"][1] == 0.0 and "8479.6000" in rows["8479.9010"][0]
    assert rows["8479.9090"][0] == "Machines and mechanical appliances having individual functions - Parts - Other"
    assert rows["8525.6070"] == ("Modems", 10.0) and rows["7304.1900"][1] == 20.0


def test_complete_flow_is_wired():
    src = (ROOT / "services" / "landed_cost.py").read_text()
    for fn in ("def source_via_nikeon", "def from_costing", "def make_quotation", "def load_tariff",
               "def load_hs_codes", "def import_rates", "def refresh_actuals", "def daily_actuals",
               "def unchecked_codes"):
        assert fn in src
    hooks = (ROOT / "hooks.py").read_text()
    assert "landed_cost.daily_actuals" in hooks and "landed_cost.pct_before_save" in hooks
    assert "Source via NIKEON" in (ROOT / "public" / "js" / "opportunity.js").read_text()
    assert "Send to IPSOL" in (ROOT / "public" / "js" / "costing_sheet.js").read_text()
    assert (ROOT / "ipsol_comms" / "report" / "landed_cost_variance" / "landed_cost_variance.py").exists()


def test_nikeon_rfq_on_ipsol_case_is_rerouted():
    src = (ROOT / "services" / "landed_cost.py").read_text()
    assert "def route_rfq" in src and "def move_rfq_to_nikeon" in src
    assert "landed_cost.route_rfq" in (ROOT / "hooks.py").read_text()
    assert "move_rfq_to_nikeon(rfq)" in (ROOT / "services" / "suppliers.py").read_text()


SRO_SAMPLE = """214 3916.2000 Of polymers of vinyl chloride 16.0
215 391 7 391 0 Heat shrinkable sleeves and tubes 8.0
216 391 7 3990 Other 4.0
520 8481.3010 For tyre tubes 12.8
600 87.03 Motor cars and other motor vehicles 40.0
601 8415.10 Air conditioning machines, window or wall types 20.0"""


def test_rd_sro_matching_errs_towards_listed():
    assert logic.rd_listed("3917.3990", SRO_SAMPLE)          # spaces inside the code
    assert logic.rd_listed("3917.3910", SRO_SAMPLE)
    assert logic.rd_listed("8481.3010", SRO_SAMPLE)
    assert logic.rd_listed("8703.2390", SRO_SAMPLE)          # whole heading listed
    assert logic.rd_listed("8415.1090", SRO_SAMPLE)          # 6-digit subheading listed
    assert not logic.rd_listed("3917.4000", SRO_SAMPLE)
    assert not logic.rd_listed("8481.2000", SRO_SAMPLE)
    assert not logic.rd_listed("8421.3990", SRO_SAMPLE)
    assert not logic.rd_listed("3917.3200", SRO_SAMPLE)
