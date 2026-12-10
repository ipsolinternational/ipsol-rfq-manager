"""Landed cost of an import into Pakistan, in PKR (no frappe import, unit-tested).

One line = one item at a foreign CIF / CIP (or CFR / CPT) value. Per line:

    pkr        = value x effective rate (bank selling rate + FX buffer %)
    insurance  = pkr x insurance %          (0 when the price already includes it)
    cif        = pkr + insurance
    av         = cif x (1 + landing %)      assessable value (valuation only)
    cd, acd, rd, fed = av x their %
    vst        = av + cd + acd + rd + fed   value for sales tax
    st, vat    = vst x sales tax 18%, vst x additional sales tax 3% (commercial import, value addition)
    it         = (vst + st + vat) x income-tax %   advance tax s.148
    charges    = local charges spread over the lines (by value, weight or quantity)
    cost       = cif + cd + acd + rd + fed + it + charges (+ st + vat if not claimed back)
    landed     = cost + contingency %
    selling    = landed x (1 + margin %), unit price rounded UP to whole rupees

The price never goes below landed x (1 + floor %): such lines are flagged.
"""

import math

BASES = ("Fixed", "% of CIF", "% of Assessable Value", "Per Container", "Per Kg")
ALLOCATIONS = ("Value", "Weight", "Quantity")
IT_PARTS = ("I", "II", "III")


def _f(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def acd_for(cd, slabs):
    """Additional customs duty by customs-duty slab: slabs = [(min cd %, acd %)], highest
    matching min wins."""
    rate = 0.0
    for minimum, acd in sorted(slabs or [], key=lambda s: _f(s[0])):
        if _f(cd) >= _f(minimum):
            rate = _f(acd)
    return rate


def charge_amount(charge, cif_total, av_total):
    basis, rate, qty = charge.get("basis") or "Fixed", _f(charge.get("rate")), _f(charge.get("quantity"))
    if basis == "% of CIF":
        return cif_total * rate / 100
    if basis == "% of Assessable Value":
        return av_total * rate / 100
    if basis in ("Per Container", "Per Kg"):
        return rate * (qty or 0)
    return rate


def compute(lines, charges, s):
    """lines: dicts with qty, rate_foreign (unit value), weight_kg, customs_duty,
    additional_customs_duty (None = by slab), regulatory_duty, federal_excise_duty,
    sales_tax (None = default), income_tax_part, margin_percent (None = default).
    charges: dicts with basis, rate, quantity, allocate_by.
    s: settings dict (bank_rate, fx_buffer, insurance_percent, landing_percent,
    sales_tax, value_addition_tax, it_rates {part: %}, acd_slabs, contingency_percent,
    default_margin, margin_floor, input_tax_recoverable, customer_gst).
    Fills each line and returns the totals."""
    rate = _f(s.get("bank_rate")) * (1 + _f(s.get("fx_buffer")) / 100)
    ins_pct, land_pct = _f(s.get("insurance_percent")), _f(s.get("landing_percent"))
    it_rates = s.get("it_rates") or {}
    recoverable = bool(s.get("input_tax_recoverable", True))
    for ln in lines:
        qty = _f(ln.get("qty")) or 0
        amount = qty * _f(ln.get("rate_foreign"))
        pkr = amount * rate
        cif = pkr * (1 + ins_pct / 100)
        av = cif * (1 + land_pct / 100)
        cd_pct = _f(ln.get("customs_duty"))
        acd_pct = acd_for(cd_pct, s.get("acd_slabs")) if ln.get("additional_customs_duty") is None \
            else _f(ln.get("additional_customs_duty"))
        st_pct = _f(s.get("sales_tax")) if ln.get("sales_tax") is None else _f(ln.get("sales_tax"))
        cd, acd = av * cd_pct / 100, av * acd_pct / 100
        rd, fed = av * _f(ln.get("regulatory_duty")) / 100, av * _f(ln.get("federal_excise_duty")) / 100
        vst = av + cd + acd + rd + fed
        st, vat = vst * st_pct / 100, vst * _f(s.get("value_addition_tax")) / 100
        part = ln.get("income_tax_part") or "III"
        it = (vst + st + vat) * _f(it_rates.get(part, it_rates.get("III"))) / 100
        ln.update({"amount_foreign": amount, "cif_pkr": cif, "assessable_value": av,
                   "additional_customs_duty_used": acd_pct, "customs_duty_amount": cd, "acd_amount": acd,
                   "rd_amount": rd, "fed_amount": fed, "sales_tax_amount": st, "vat_amount": vat,
                   "income_tax_amount": it})
    cif_total = sum(ln["cif_pkr"] for ln in lines)
    av_total = sum(ln["assessable_value"] for ln in lines)
    weights = sum(_f(ln.get("weight_kg")) for ln in lines)
    qtys = sum(_f(ln.get("qty")) for ln in lines)
    for ln in lines:
        ln["charges"] = 0.0
    charge_total = 0.0
    for ch in charges or []:
        amt = charge_amount(ch, cif_total, av_total)
        ch["amount"] = amt
        charge_total += amt
        by = ch.get("allocate_by") or "Value"
        for ln in lines:
            if by == "Weight" and weights:
                share = _f(ln.get("weight_kg")) / weights
            elif by == "Quantity" and qtys:
                share = _f(ln.get("qty")) / qtys
            else:
                share = ln["cif_pkr"] / cif_total if cif_total else (1 / len(lines) if lines else 0)
            ln["charges"] += amt * share
    cont_pct, floor = _f(s.get("contingency_percent")), _f(s.get("margin_floor"))
    default_margin = _f(s.get("default_margin"))
    for ln in lines:
        taxes = ln["customs_duty_amount"] + ln["acd_amount"] + ln["rd_amount"] + ln["fed_amount"] \
            + ln["income_tax_amount"] + (0 if recoverable else ln["sales_tax_amount"] + ln["vat_amount"])
        cost = ln["cif_pkr"] + taxes + ln["charges"]
        ln["contingency"] = cost * cont_pct / 100
        ln["landed_cost"] = cost + ln["contingency"]
        qty = _f(ln.get("qty"))
        ln["unit_landed"] = ln["landed_cost"] / qty if qty else 0.0
        margin = default_margin if ln.get("margin_percent") is None else _f(ln.get("margin_percent"))
        ln["applied_margin"] = margin
        ln["selling_rate"] = float(math.ceil(ln["unit_landed"] * (1 + margin / 100) - 1e-9)) if qty else 0.0
        ln["selling_amount"] = ln["selling_rate"] * qty
        ln["floor_rate"] = float(math.ceil(ln["unit_landed"] * (1 + floor / 100) - 1e-9)) if qty else 0.0
        ln["below_floor"] = 1 if qty and ln["selling_rate"] < ln["floor_rate"] else 0
    landed = sum(ln["landed_cost"] for ln in lines)
    selling = sum(ln["selling_amount"] for ln in lines)
    gst = selling * _f(s.get("customer_gst", s.get("sales_tax"))) / 100
    keys = ("customs_duty_amount", "acd_amount", "rd_amount", "fed_amount", "sales_tax_amount", "vat_amount",
            "income_tax_amount", "contingency")
    totals = {k: sum(ln[k] for ln in lines) for k in keys}
    totals.update({
        "effective_rate": rate, "cif_pkr": cif_total, "assessable_value": av_total, "charges": charge_total,
        "landed_cost": landed, "selling_total": selling, "gst": gst, "total_with_gst": selling + gst,
        "margin_amount": selling - landed, "margin_percent": (selling - landed) / landed * 100 if landed else 0.0,
        "below_floor": sum(ln["below_floor"] for ln in lines),
        "cash_at_port": sum(totals[k] for k in keys[:-1]),
    })
    return totals


# ------------------------------------------------------------ parsing helpers
def parse_slabs(text):
    slabs = []
    for line in (text or "").splitlines():
        if ":" in line:
            a, b = line.split(":", 1)
            try:
                slabs.append((float(a.strip().rstrip("%")), float(b.strip().rstrip("%"))))
            except ValueError:
                continue
    return slabs or [(0, 0), (20, 2), (25, 4)]


def _norm_code(code):
    digits = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(digits) < 8:
        return None
    return f"{digits[:4]}.{digits[4:8]}"


def hs_rows(payload):
    """FBR DI 'itemdesccode' answer -> [(code, description)], whatever the key spelling."""
    rows = payload if isinstance(payload, list) else (payload or {}).get("data") or []
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        keys = {k.lower().replace("_", ""): v for k, v in row.items()}
        code = keys.get("hscode") or keys.get("code")
        desc = keys.get("description") or keys.get("desc")
        if _norm_code(code):
            out.append((code, (desc or "").strip()))
    return out


RATE_COLUMNS = {"hscode": "hs", "pctcode": "hs", "hs": "hs", "pct": "hs", "description": "description",
                "cd": "customs_duty", "customsduty": "customs_duty", "acd": "additional_customs_duty",
                "additionalcustomsduty": "additional_customs_duty", "rd": "regulatory_duty",
                "regulatoryduty": "regulatory_duty", "fed": "federal_excise_duty",
                "federalexciseduty": "federal_excise_duty", "salestax": "sales_tax", "st": "sales_tax",
                "part": "income_tax_part", "twelfthschedulepart": "income_tax_part", "sro": "sro_reference"}


def rate_rows(table):
    """[[header…], [row…]] -> list of PCT Code values (pure helper)."""
    if not table:
        return []
    cols = [RATE_COLUMNS.get("".join(ch for ch in str(h or "").lower() if ch.isalnum())) for h in table[0]]
    out = []
    for row in table[1:]:
        rec = {}
        for col, value in zip(cols, row):
            if col and value not in (None, ""):
                rec[col] = value
        if not _norm_code(rec.get("hs")):
            continue
        for key in ("customs_duty", "additional_customs_duty", "regulatory_duty", "federal_excise_duty", "sales_tax"):
            if key in rec:
                rec[key] = _f(str(rec[key]).replace("%", "").strip())
        if "additional_customs_duty" in rec:
            rec["acd_from_slab"] = 0
        if "income_tax_part" in rec:
            part = str(rec["income_tax_part"]).upper().replace("PART", "").strip()
            rec["income_tax_part"] = part if part in ("I", "II", "III") else "III"
        out.append(rec)
    return out




# ------------------------------------------------------------ tariff text
import re as _re

_CODE = _re.compile(r"^(\d{4})\s?\.\s?(\d{4})\b\s*(.*)$")
_HEADING = _re.compile(r"^(\d{2}\.\d{2})\s+(.*)$")
_RATE = _re.compile(r"(?:^|\s)(\d{1,3}(?:\.\d+)?)\s*$")
CD_RATES = {0, 3, 5, 10, 11, 15, 16, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 90, 100}


def _rate_at_end(text):
    m = _RATE.search(text or "")
    if not m:
        return None, text
    value = float(m.group(1))
    if value not in CD_RATES:
        return None, text
    return value, text[:m.start()].rstrip()


def parse_tariff_text(text):
    """Pakistan Customs Tariff text (one line per printed line) -> [(code, description, cd %)].
    A code line runs on over the next lines until a customs-duty rate closes it.
    'Other' lines get their heading and group in the description, so search finds them."""
    out, current, heading, group = [], None, "", ""

    def close(rate):
        nonlocal current
        code, parts = current
        desc = " ".join(p.strip(" -") for p in parts if p.strip(" -")).strip()
        if desc.lower().rstrip(".:") in ("other", "others") or len(desc) < 4:
            desc = " - ".join(x for x in (heading, group, desc) if x)
        out.append((code, _re.sub(r"\s+", " ", desc), rate))
        current = None

    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _CODE.match(line)
        if m and current and m.group(3)[:1] not in ("", "-") and not m.group(3).strip().replace(".", "").isdigit():
            m = None                    # "8479.8210, 8479.8230 & ..." continues a description
        if m:
            if current:
                current = None          # previous code had no rate (specific duty): skipped
            code, rest = f"{m.group(1)}.{m.group(2)}", m.group(3)
            current = (code, [])
            rate, rest = _rate_at_end(rest)
            current[1].append(rest)
            if rate is not None:
                close(rate)
            continue
        h = _HEADING.match(line)
        if h and not current:
            heading, group = h.group(2).rstrip(".:;,")[:80], ""
            continue
        if current:
            rate, rest = _rate_at_end(line)
            if rest:
                current[1].append(rest)
            if rate is not None:
                close(rate)
        elif line.startswith("-") and line.endswith(":"):
            group = line.strip(" -:")[:60]
    return out


# ------------------------------------------------------------ RD SRO matching
def _digits_pattern(digits, dot_after=None, dot_required=False):
    parts = []
    for i, d in enumerate(digits):
        if i and i == dot_after:
            parts.append(r"\s?\.\s?" if dot_required else r"\s?\.?\s?")
        elif i:
            parts.append(r"\s?")
        parts.append(d)
    return "".join(parts)


def rd_listed(code, text):
    """True when a PCT code (0000.0000) may be listed in the regulatory-duty SRO text:
    the full code, its 6-digit subheading (0000.00) or its heading (00.00), written
    with or without the stray spaces PDF text puts inside numbers. Errs towards
    'listed' (a person checks it), never towards 'not listed'."""
    digits = code.replace(".", "")
    if len(digits) != 8 or not digits.isdigit():
        return True
    full = r"(?<!\d)" + _digits_pattern(digits, dot_after=4) + r"(?!\s?\d)"
    sub6 = r"(?<![\d.])" + _digits_pattern(digits[:6], dot_after=4, dot_required=True) + r"(?!\s?\d)"
    head = r"(?<![\d.])" + _digits_pattern(digits[:4], dot_after=2, dot_required=True) + r"(?!\s?\d)"
    return any(_re.search(p, text) for p in (full, sub6, head))
