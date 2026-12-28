from ipsol_comms.services import freight_calc as fc


def test_sizes_and_ratings():
    assert fc.size_inches('1-1/2"') == 1.5 and fc.size_inches('3/4"') == 0.75 and fc.size_inches('4"') == 4
    assert fc.size_inches("DN50") == 2 and fc.rating_class("Class 800") == 800


def test_families_and_weights():
    assert fc.piece_weight("Globe", '1/2"', "Class 800", "SW", "A-105") == ("forged_globe", 2.0)
    assert fc.piece_weight("Gate", '4"', "Class 150", "FLGD.", "A-105")[0] == "flanged_gate"
    assert fc.piece_weight("Ball", '1/2"', "Class 150", "Threaded", "A-105 Galvanized")[0] == "threaded_ball"
    assert fc.piece_weight("Check", '1/2"', "Class 300", "SW", "SS-304")[0] == "small_ss"
    f, kg = fc.piece_weight("Ball", '2"', "Class 300", "RF Flanged", "WCB")
    assert f == "flanged_ball" and kg == round(14 * 1.35, 2)


def test_parse_both_description_styles():
    old = 'Tag: 107 | Type: Globe | Size: 1/2" | Rating: Class 150 | End Type: SW | Material: SS-304'
    assert fc.parse_description(old) == {"type": "Globe", "size": '1/2"', "rating": "Class 150", "end": "SW",
                                         "material": "SS-304"}
    new = ("<p><b>Type:</b> Globe Valve<br><b>Quantity:</b> 1 Nos</p><ul><li><b>Size:</b> 1/2&quot;</li>"
           "<li><b>Pressure rating:</b> Class 800</li><li><b>End connection:</b> SW</li></ul>")
    d = fc.parse_description(new)
    assert d["size"] == '1/2"' and d["rating"] == "Class 800" and d["end"] == "SW" and d["type"] == "Globe Valve"


def test_packing_splits_small_and_flanged_and_totals():
    lines = [{"type": "Globe", "size": '1/2"', "rating": "Class 800", "end": "SW", "qty": 100},
             {"type": "Gate", "size": '4"', "rating": "Class 150", "end": "FLGD", "qty": 2}]
    r = fc.estimate_packing(lines)
    small = [c for c in r["cases"] if c["contents"].startswith("Forged")]
    assert all(c["net_kg"] <= fc.SMALL_CASE["max_net"] for c in small) and sum(c["net_kg"] for c in small) == 200
    assert any(c["contents"] == "Flanged valves" for c in r["cases"])
    t = r["totals"]
    assert t["pieces"] == 102 and t["gross_kg"] > t["net_kg"] == 280
    assert t["chargeable_wm"] == max(t["cbm"], t["gross_kg"] / 1000)


def test_enquiry_and_sheet_carry_no_customer_data():
    r = fc.estimate_packing([{"type": "Globe", "size": '1"', "rating": "Class 800", "end": "SW", "qty": 3,
                              "tag": "107-DALDA", "description": "Descon"}])
    html = fc.enquiry_html(r["totals"], "Wenzhou, China", "Ningbo", "Karachi, Pakistan", inland="Lahore")
    rows = fc.packing_rows(r)
    blob = html + str(rows)
    assert "DALDA" not in blob and "Descon" not in blob and "107" not in blob
    assert "CFR Karachi" in html and "Lahore" in html and rows[4][0] == "Case No."
