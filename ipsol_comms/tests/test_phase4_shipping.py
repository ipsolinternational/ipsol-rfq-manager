import json
from pathlib import Path

from ipsol_comms.services.shipping_calc import package_cbm, totals

ROOT = Path(__file__).resolve().parents[1]


def test_package_volume_and_totals_sea():
    packages = [{"length_cm": 120, "width_cm": 80, "height_cm": 100, "net_weight": 400, "gross_weight": 430},
                {"length_cm": 50, "width_cm": 50, "height_cm": 50, "net_weight": 60, "gross_weight": 70}]
    items = [{"qty": 16, "rate": 50}, {"qty": 32, "rate": 8}]
    t = totals(packages, items, "Sea")
    assert package_cbm(120, 80, 100) == 0.96 and packages[1]["cbm"] == 0.125
    assert t == {"total_packages": 2, "total_qty": 48.0, "total_net_weight": 460.0,
                 "total_gross_weight": 500.0, "total_cbm": 1.085, "chargeable_weight": 0.0}
    assert [i["amount"] for i in items] == [800.0, 256.0]


def test_air_chargeable_weight_is_higher_of_actual_and_volume():
    light = [{"length_cm": 100, "width_cm": 100, "height_cm": 100, "gross_weight": 50}]
    assert totals(light, [], "Air")["chargeable_weight"] == 167.0
    heavy = [{"length_cm": 50, "width_cm": 50, "height_cm": 50, "gross_weight": 300}]
    assert totals(heavy, [], "Air")["chargeable_weight"] == 300.0


def test_item_weights_used_when_no_packages():
    t = totals([], [{"qty": 2, "net_weight": 10, "gross_weight": 12}], "Sea")
    assert t["total_net_weight"] == 10 and t["total_gross_weight"] == 12 and t["total_packages"] == 0


def test_phase4_wiring_and_prints():
    hooks = (ROOT / "hooks.py").read_text()
    for needle in ("shipping.si_before_submit", "shipping.si_before_validate", "public/js/shipment_file.js",
                   "shipping.shipment_for_invoice", "shipping.shipment_line"):
        assert needle in hooks
    setup = (ROOT / "setup.py").read_text()
    for needle in ("IPSOL Packing List", "IPSOL Draft BL Instruction", "IPSOL Draft AWB Instruction",
                   "IPSOL Commercial Invoice", "custom_ci_no", "ensure_phase4()"):
        assert needle in setup
    sf = json.loads((ROOT / "ipsol_comms/doctype/shipment_file/shipment_file.json").read_text())
    names = {f["fieldname"] for f in sf["fields"]}
    for field in ("shipper", "consignee", "notify_party", "bl_awb_no", "hawb_no", "vessel_flight", "packages",
                  "items", "total_cbm", "chargeable_weight", "goods_description", "custom_customer_email_threads"):
        assert field in names
    shipping = (ROOT / "services/shipping.py").read_text()
    assert 'f"CI-{case_no}"' in shipping and '== "NGT"' in shipping
    for name in ("packing_list", "bl_instruction", "awb_instruction", "commercial_invoice"):
        html = (ROOT / "print_formats" / f"{name}.html").read_text()
        assert 'id="header-html"' in html and 'class="sig"' in html   # sign & stamp box (bank / LC / CAD)


def test_freight_sync_never_touches_manual_rows():
    q = (ROOT / "services/quotation.py").read_text()
    assert '.endswith("Freight + Docs")' in q


def test_partial_shipments_numbered_by_part_with_limit():
    shipping = (ROOT / "services/shipping.py").read_text()
    assert "MAX_PARTIAL_SHIPMENTS = 3" in shipping
    assert 'f"SHP-{case_no}-{part:02d}"' in shipping and 'f"{base}-{part:02d}"' in shipping
    assert "Partial shipment is not allowed" in shipping and 'setting == "Allowed"' in shipping
    assert "custom_partial_shipment" in (ROOT / "setup.py").read_text()
    sf = json.loads((ROOT / "ipsol_comms/doctype/shipment_file/shipment_file.json").read_text())
    names = {f["fieldname"] for f in sf["fields"]}
    assert {"shipment_part", "supplier", "dispatched_from", "partial_shipment"} <= names
