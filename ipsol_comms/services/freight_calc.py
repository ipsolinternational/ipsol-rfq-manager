"""Estimated packing list for a freight enquiry at quotation stage (pure - no frappe).

Weights are typical catalogue weights (kg per piece) for industrial valves; packing groups the
pieces into export plywood cases. The result is an ESTIMATE for forwarders to quote on, marked as
such; the actual packing list comes from the supplier before shipment.
"""

import re

# kg per piece by valve family -> {size_in: kg}. Forged = API 602 class 800 SW/NPT (globe/gate/check),
# cast flanged = class 150 / 300 RF.
WEIGHTS = {
    "forged_globe": {0.5: 2.0, 0.75: 2.6, 1: 3.9, 1.5: 7.5, 2: 11.0},
    "forged_gate": {0.5: 1.8, 0.75: 2.3, 1: 3.4, 1.5: 6.5, 2: 9.5},
    "forged_check": {0.5: 1.6, 0.75: 2.1, 1: 3.1, 1.5: 6.0, 2: 8.5},
    "forged_ball": {0.5: 1.3, 0.75: 1.8, 1: 2.8, 1.5: 5.0, 2: 7.5},
    "small_ss": {0.5: 1.4, 0.75: 1.9, 1: 2.8},            # class 150/300 SS SW dosing valves
    "threaded_ball": {0.5: 0.45, 0.75: 0.7, 1: 1.1, 1.5: 2.2, 2: 3.6},
    "flanged_gate": {2: 18, 3: 28, 4: 40, 6: 70, 8: 115, 10: 170, 12: 240},
    "flanged_globe": {2: 21, 3: 34, 4: 52, 6: 95, 8: 160, 10: 250, 12: 340},
    "flanged_check": {2: 15, 3: 25, 4: 36, 6: 62, 8: 100, 10: 150, 12: 210},
    "flanged_ball": {2: 14, 3: 24, 4: 36, 6: 75, 8: 130, 10: 210, 12: 300},
}
RATING_FACTOR = {150: 1.0, 300: 1.35, 600: 1.9, 900: 2.6, 1500: 3.3}

SMALL_CASE = {"l": 100, "w": 80, "h": 70, "tare": 35, "max_net": 260}   # cm / kg
NET_DENSITY_SMALL = 520.0     # kg of small valves per m3 of case (with carton + foam)
NET_DENSITY_LARGE = 330.0     # flanged valves


def size_inches(text):
    """'1-1/2"' -> 1.5, '3/4"' -> 0.75, '4"' -> 4, 'DN50' -> 2."""
    s = (text or "").strip().lower().replace("inch", "").replace('"', "").replace("''", "").strip()
    m = re.match(r"dn\s*(\d+)", s)
    if m:
        return round(int(m.group(1)) / 25.0 * 4) / 4
    m = re.match(r"(\d+)\s*[- ]\s*(\d+)/(\d+)", s)
    if m:
        return int(m.group(1)) + int(m.group(2)) / int(m.group(3))
    m = re.match(r"(\d+)/(\d+)", s)
    if m:
        return int(m.group(1)) / int(m.group(2))
    m = re.match(r"(\d+(?:\.\d+)?)", s)
    return float(m.group(1)) if m else 0.0


def rating_class(text):
    m = re.search(r"(\d{3,4})", text or "")
    return int(m.group(1)) if m else 0


def _interp(table, size):
    keys = sorted(table)
    if size <= keys[0]:
        return table[keys[0]] * max(size / keys[0], 0.5) if size else table[keys[0]]
    if size >= keys[-1]:
        return table[keys[-1]] * (size / keys[-1]) ** 2
    for a, b in zip(keys, keys[1:]):
        if a <= size <= b:
            return table[a] + (table[b] - table[a]) * (size - a) / (b - a)
    return table[keys[-1]]


def family(vtype, end, material, size, rating):
    t, e, m = (vtype or "").lower(), (end or "").lower(), (material or "").lower()
    kind = "ball" if "ball" in t else "check" if "check" in t else "gate" if "gate" in t else "globe"
    flanged = any(k in e for k in ("flg", "flange", "rf", "rtj")) or size > 2
    if flanged:
        return "flanged_" + kind
    if kind == "ball" and ("thread" in e or "npt" in e or "galv" in m):
        return "threaded_ball"
    if rating and rating < 800 and ("ss" in m or "316" in m or "304" in m):
        return "small_ss"
    return "forged_" + kind


def piece_weight(vtype, size_text, rating_text, end="", material=""):
    size = size_inches(size_text)
    rating = rating_class(rating_text)
    fam = family(vtype, end, material, size, rating)
    kg = _interp(WEIGHTS[fam], size or 0.5)
    if fam.startswith("flanged_") and rating in RATING_FACTOR:
        kg *= RATING_FACTOR[rating]
    return fam, round(kg, 2)


def estimate_packing(lines):
    """lines: [{"description", "type", "size", "rating", "end", "material", "qty"}] ->
    {"lines": [...with unit_kg, net_kg], "cases": [...], totals}."""
    out, small, large = [], [], []
    for ln in lines:
        fam, kg = piece_weight(ln.get("type"), ln.get("size"), ln.get("rating"), ln.get("end"), ln.get("material"))
        qty = float(ln.get("qty") or 1)
        row = dict(ln, family=fam, unit_kg=kg, net_kg=round(kg * qty, 2))
        out.append(row)
        (large if fam.startswith("flanged_") else small).append(row)
    cases = []
    # small valves: fill standard cases up to max_net
    load = 0.0
    for row in sorted(small, key=lambda r: -r["net_kg"]):
        if not cases or cases[-1]["kind"] != "small" or load + row["net_kg"] > SMALL_CASE["max_net"]:
            cases.append({"kind": "small", "net": 0.0, "pieces": 0})
            load = 0.0
        cases[-1]["net"] += row["net_kg"]
        cases[-1]["pieces"] += int(float(row.get("qty") or 1))
        load += row["net_kg"]
    if large:
        net = sum(r["net_kg"] for r in large)
        n = max(1, int(-(-net // 400)))            # ~400 kg net per flanged-valve case
        for i in range(n):
            cases.append({"kind": "large", "net": net / n,
                          "pieces": int(sum(float(r.get("qty") or 1) for r in large) / n + 0.999)})
    packed = []
    for i, c in enumerate(cases, 1):
        if c["kind"] == "small":
            vol = max(c["net"] / NET_DENSITY_SMALL, 0.12)
            h = max(30, min(SMALL_CASE["h"], round(vol / (SMALL_CASE["l"] * SMALL_CASE["w"] / 1e4) * 100 / 5) * 5))
            l, w, tare = SMALL_CASE["l"], SMALL_CASE["w"], SMALL_CASE["tare"] * (0.6 + 0.4 * h / SMALL_CASE["h"])
        else:
            vol = max(c["net"] / NET_DENSITY_LARGE, 0.3)
            l, w = 120, 100
            h = max(50, min(110, round(vol / 1.2 * 100 / 5) * 5))
            tare = 55
        cbm = l * w * h / 1e6
        packed.append({"case_no": f"C-{i:02d}", "packing": "Export plywood case (ISPM-15), palletised",
                       "pieces": c["pieces"], "length_cm": l, "width_cm": w, "height_cm": h,
                       "net_kg": round(c["net"], 1), "gross_kg": round(c["net"] + tare, 1), "cbm": round(cbm, 3),
                       "contents": "Forged/small valves" if c["kind"] == "small" else "Flanged valves"})
    tot = {"cases": len(packed), "pieces": int(sum(float(r.get("qty") or 1) for r in out)),
           "net_kg": round(sum(p["net_kg"] for p in packed), 1),
           "gross_kg": round(sum(p["gross_kg"] for p in packed), 1),
           "cbm": round(sum(p["cbm"] for p in packed), 3)}
    tot["chargeable_wm"] = round(max(tot["cbm"], tot["gross_kg"] / 1000.0), 3)   # sea LCL W/M (1 t = 1 m3)
    return {"lines": out, "cases": packed, "totals": tot}


# ---------------------------------------------------------------- item descriptions -> valve data
_KEYS = {"type": "type", "size": "size", "rating": "rating", "pressure rating": "rating", "class": "rating",
         "end type": "end", "end connection": "end", "ends": "end", "material": "material", "body": "material"}


def parse_description(text):
    """Valve data from an item description: the old one-line 'Type: Globe | Size: 1/2" | ...' style or
    the readable style ('Type: ...' lines and 'Label: value' bullets, HTML already stripped to lines)."""
    out = {}
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", text or "", flags=re.I)
    s = re.sub(r"<[^>]+>", "", s).replace("&quot;", '"').replace("&amp;", "&").replace("&nbsp;", " ")
    for part in re.split(r"\n|\s\|\s", s):
        m = re.match(r"\s*([A-Za-z .]+?)\s*:\s*(.+?)\s*$", part)
        if not m:
            continue
        key = _KEYS.get(m.group(1).strip().lower().rstrip("."))
        if key and key not in out:
            out[key] = m.group(2).strip()
    return out


def enquiry_html(totals, pickup, pol, pod, ready="approx. 4-6 weeks after order",
                 commodity="Industrial valves (forged and cast steel), non-hazardous, HS 8481.80",
                 inland=None):
    """Body of the freight enquiry to forwarders: route and cargo only - never customer or project names."""
    def esc(x):
        return str(x).replace("&", "&amp;").replace("<", "&lt;")
    inl = f"<li>Optional: customs clearance at {esc(pod.split(',')[0])} and inland delivery to {esc(inland)}, shown separately</li>" if inland else ""
    return (
        "<p>Dear Sir/Ma'am,</p><p>Please quote your best <b>sea freight (LCL)</b> charges for the shipment below. "
        "The estimated packing list is attached.</p>"
        "<p><b>▸ ROUTING</b></p><ul>"
        f"<li><b>Pick-up:</b> {esc(pickup)} (EXW; full address at booking)</li>"
        f"<li><b>Port of loading:</b> {esc(pol)}</li><li><b>Port of discharge:</b> {esc(pod)}</li>"
        f"<li><b>Basis required:</b> EXW pick-up to CFR {esc(pod.split(',')[0])} (pick-up, export clearance, "
        "origin charges and ocean freight)</li></ul>"
        "<p><b>▸ CARGO</b></p><ul>"
        f"<li><b>Commodity:</b> {esc(commodity)}</li>"
        f"<li><b>Packing:</b> {totals['cases']} export plywood cases (ISPM-15), palletised</li>"
        f"<li><b>Gross weight:</b> approx. {totals['gross_kg']:g} kg</li>"
        f"<li><b>Volume:</b> approx. {totals['cbm']:g} CBM</li><li><b>Cargo ready:</b> {esc(ready)}</li></ul>"
        "<p>Weights and dimensions are estimates (±15%); the final packing list will be shared before booking.</p>"
        "<p><b>▸ PLEASE INCLUDE IN YOUR QUOTATION</b></p><ul>"
        "<li>Breakdown: pick-up, export customs, origin charges, ocean freight</li>"
        f"<li>{esc(pod.split(',')[0])} destination charges (DO, THC etc.), shown separately</li>{inl}"
        "<li>Transit time, carrier / routing, sailing frequency and quotation validity</li></ul>"
        "<p>This is for a quotation at enquiry stage; your early reply is appreciated.</p>")


def packing_rows(result):
    """Rows for the estimated packing list spreadsheet (no tags, drawings or customer references)."""
    names = {"forged_globe": "Forged steel globe valve", "forged_gate": "Forged steel gate valve",
             "forged_check": "Forged steel check valve", "forged_ball": "Forged steel ball valve",
             "small_ss": "Stainless steel valve", "threaded_ball": "Ball valve, threaded",
             "flanged_gate": "Cast steel gate valve, flanged", "flanged_globe": "Cast steel globe valve, flanged",
             "flanged_check": "Cast steel check valve, flanged", "flanged_ball": "Cast steel ball valve, flanged"}
    t = result["totals"]
    rows = [["ESTIMATED PACKING LIST - FOR FREIGHT QUOTATION ONLY"],
            ["Weights and dimensions are estimates (±15%); the final packing list will be issued before shipment."],
            [], ["A. PACKAGES"],
            ["Case No.", "Packing", "Contents", "Pcs", "L (cm)", "W (cm)", "H (cm)", "Net (kg)", "Gross (kg)", "CBM"]]
    for c in result["cases"]:
        rows.append([c["case_no"], c["packing"], c["contents"], c["pieces"], c["length_cm"], c["width_cm"],
                     c["height_cm"], c["net_kg"], c["gross_kg"], c["cbm"]])
    rows.append(["TOTAL", "", "", t["pieces"], "", "", "", t["net_kg"], t["gross_kg"], t["cbm"]])
    rows += [[], ["B. CONTENTS (SUMMARY)"], ["No.", "Description", "Pcs", "Unit wt (kg)", "Net (kg)"]]
    groups = {}
    for ln in result["lines"]:
        k = (ln["family"], ln.get("size") or "", ln.get("rating") or "", ln.get("end") or "")
        g = groups.setdefault(k, [0.0, ln["unit_kg"], 0.0])
        g[0] += float(ln.get("qty") or 1)
        g[2] += ln["net_kg"]
    for i, (k, g) in enumerate(sorted(groups.items(), key=lambda kv: (kv[0][0].startswith("flanged"), kv[0])), 1):
        desc = " ".join(x for x in (names.get(k[0], "Valve"), k[1], k[2]) if x) + (f", {k[3]}" if k[3] else "")
        rows.append([i, desc, int(g[0]), g[1], round(g[2], 1)])
    rows += [[], [f"Chargeable (sea LCL, W/M 1 t = 1 m3): {t['chargeable_wm']} W/M"]]
    return rows
