"""Packing totals (pure Python, unit-tested)."""

AIR_KG_PER_CBM = 167.0   # IATA volumetric factor (6000 cm3 per kg)


def _f(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def package_cbm(length_cm, width_cm, height_cm):
    return round(_f(length_cm) * _f(width_cm) * _f(height_cm) / 1_000_000.0, 3)


def totals(packages, items, mode="Sea"):
    """packages / items: lists of dicts. Fills package cbm and item amount;
    returns the shipment totals. Package weights win over item weights."""
    for p in packages:
        p["cbm"] = package_cbm(p.get("length_cm"), p.get("width_cm"), p.get("height_cm"))
    for i in items:
        i["amount"] = round(_f(i.get("qty")) * _f(i.get("rate")), 2)
    net = sum(_f(p.get("net_weight")) for p in packages) or sum(_f(i.get("net_weight")) for i in items)
    gross = sum(_f(p.get("gross_weight")) for p in packages) or sum(_f(i.get("gross_weight")) for i in items)
    cbm = round(sum(p["cbm"] for p in packages), 3)
    chargeable = round(max(gross, cbm * AIR_KG_PER_CBM), 2) if mode == "Air" else 0.0
    return {"total_packages": len(packages), "total_qty": round(sum(_f(i.get("qty")) for i in items), 3),
            "total_net_weight": round(net, 2), "total_gross_weight": round(gross, 2), "total_cbm": cbm,
            "chargeable_weight": chargeable}
