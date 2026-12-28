"""Costing Sheet arithmetic (pure Python, unit-tested).

Each line: supplier price x qty, converted to the quotation currency, plus its
share of the extra costs = landed cost; margin % on landed cost = selling price.
Freight + documents can be charged to the customer as a separate line (CFR /
CPT offers) instead of being spread into the item prices (FOR / EXW).
"""

MIN_MARGIN = 10.0
MAX_MARGIN = 100.0
ALWAYS_ALLOCATED = ("insurance_cost", "inspection_cost", "bank_charges", "other_cost")
FREIGHT_COSTS = ("freight_cost", "documentation_cost")


def _f(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def margin_flag(margin):
    if margin < MIN_MARGIN:
        return f"Below {MIN_MARGIN:g}%"
    if margin > MAX_MARGIN:
        return f"Above {MAX_MARGIN:g}%"
    return ""


def compute(lines, costs, charge_freight_separately=True, default_margin=15.0, freight_charged=None):
    """Fill the computed values of `lines` (list of dicts) and return totals.

    costs: dict with freight_cost, documentation_cost, insurance_cost,
    inspection_cost, bank_charges, other_cost in the quotation currency.
    freight_charged: amount shown to the customer as "Freight + Docs";
    None means "same as the freight and documentation cost".
    """
    keys = ALWAYS_ALLOCATED + (() if charge_freight_separately else FREIGHT_COSTS)
    to_allocate = sum(_f(costs.get(k)) for k in keys)
    freight_docs_cost = sum(_f(costs.get(k)) for k in FREIGHT_COSTS)

    for line in lines:
        qty = _f(line.get("qty"))
        line["supplier_amount"] = round(_f(line.get("supplier_rate")) * qty, 2)
        rate = _f(line.get("exchange_rate")) or 1.0
        line["exchange_rate"] = rate
        line["cost_amount"] = round(line["supplier_amount"] * rate, 2)

    base_total = sum(l["cost_amount"] for l in lines)
    qty_total = sum(_f(l.get("qty")) for l in lines)
    totals = dict(supplier_cost=0.0, extra_cost=0.0, landed_cost=0.0, selling_total=0.0,
                  flagged_lines=0)
    remaining = round(to_allocate, 2)
    for index, line in enumerate(lines):
        if index == len(lines) - 1:
            share = remaining                      # last line takes the rounding
        elif base_total:
            share = round(to_allocate * line["cost_amount"] / base_total, 2)
        elif qty_total:
            share = round(to_allocate * _f(line.get("qty")) / qty_total, 2)
        else:
            share = 0.0
        remaining = round(remaining - share, 2)
        line["extra_cost"] = share
        line["landed_cost"] = round(line["cost_amount"] + share, 2)
        # 0 / empty on a line = use the sheet's margin (a new line's Percent field is 0).
        own = _f(line.get("margin_percent"))
        margin = own if own else _f(default_margin)
        line["applied_margin"] = margin
        qty = _f(line.get("qty"))
        selling = line["landed_cost"] * (1 + margin / 100.0)
        line["selling_rate"] = round(selling / qty, 2) if qty else 0.0
        line["selling_amount"] = round(line["selling_rate"] * qty, 2)
        line["margin_amount"] = round(line["selling_amount"] - line["landed_cost"], 2)
        line["margin_flag"] = margin_flag(margin)
        totals["supplier_cost"] += line["cost_amount"]
        totals["extra_cost"] += share
        totals["landed_cost"] += line["landed_cost"]
        totals["selling_total"] += line["selling_amount"]
        totals["flagged_lines"] += 1 if line["margin_flag"] else 0

    charged = 0.0
    if charge_freight_separately:
        charged = freight_docs_cost if freight_charged in (None, "") else _f(freight_charged)
    total_cost = totals["landed_cost"] + (freight_docs_cost if charge_freight_separately else 0.0)
    offer_total = totals["selling_total"] + charged
    margin_amount = offer_total - total_cost
    totals.update(
        freight_charged=round(charged, 2),
        total_cost=round(total_cost, 2),
        offer_total=round(offer_total, 2),
        margin_amount=round(margin_amount, 2),
        margin_percent=round(margin_amount / total_cost * 100.0, 2) if total_cost else 0.0,
    )
    for key in ("supplier_cost", "extra_cost", "landed_cost", "selling_total"):
        totals[key] = round(totals[key], 2)
    totals["margin_flag"] = margin_flag(totals["margin_percent"]) if total_cost else ""
    return totals


def next_revision(existing_names, base):
    """'QTN-2026-00120' + ['QTN-2026-00120-R00', 'QTN-2026-00120-R03'] -> 4."""
    highest = -1
    prefix = base + "-R"
    for name in existing_names or []:
        if name and name.startswith(prefix):
            tail = name[len(prefix):].split("-")[0]
            if tail.isdigit():
                highest = max(highest, int(tail))
    return highest + 1


def lowest_offer(cells, offers_ok):
    """Cheapest acceptable offer for one item. cells = {offer: {"rate_q": rate in quote currency}};
    offers_ok = offers not rejected technically. Ties go to the first offer name."""
    best = [(c["rate_q"], sq) for sq, c in cells.items() if sq in offers_ok and (c.get("rate_q") or 0) > 0]
    return min(best)[1] if best else None


TECH_ACCEPTED = ("Acceptable", "Acceptable with Deviation")


def tech_group(status):
    """Technical evaluation of an offer: acceptable / rejected / pending.
    Only acceptable offers are compared and costed; better than spec is acceptable,
    lower than spec is not."""
    if status in TECH_ACCEPTED:
        return "acceptable"
    return "rejected" if status == "Not Acceptable" else "pending"


def due_state(due_date, outstanding, today, soon_days=7):
    """Payment timeline state: paid / overdue / due_soon / upcoming / no_date."""
    from datetime import date, datetime
    if (outstanding or 0) <= 0.005:
        return "paid"
    if not due_date:
        return "no_date"
    if isinstance(due_date, str):
        due_date = datetime.strptime(due_date[:10], "%Y-%m-%d").date()
    if isinstance(today, str):
        today = datetime.strptime(today[:10], "%Y-%m-%d").date()
    days = (due_date - today).days
    if days < 0:
        return "overdue"
    return "due_soon" if days <= soon_days else "upcoming"


# ------------------------------------------------------------ commission taxes (indent business)
# Defaults only - every Indent Order shows them and the accountant can change them per order.
#   IPSOL (Pakistan): Punjab sales tax on services, standard 16% (PSTS Act 2012, indenting /
#     commission agents); income tax withheld on receipt: s.154A export of services 1% when the
#     commission comes from abroad, s.233 brokerage & commission 12% (ATL) from a Pakistani payer.
#   NIKEON (UAE): VAT 0% (export of services, Art. 31 Executive Regulations) for principals with no
#     place of residence in the UAE; 5% when the principal is resident in the UAE.
def commission_tax_rule(abbr, principal_country):
    foreign = principal_country not in ("Pakistan",)
    if abbr == "NGT":
        uae = principal_country == "United Arab Emirates"
        return {"template": f"UAE VAT {'5%' if uae else 'Zero'} - NGT", "sales_tax_rate": 5.0 if uae else 0.0,
                "income_tax_rate": 0.0,
                "income_tax_basis": "UAE: no withholding tax on commission"}
    if principal_country == "Pakistan":
        return {"template": f"Punjab Sales Tax 2026 - {abbr}", "sales_tax_rate": 16.0, "income_tax_rate": 12.0,
                "income_tax_basis": "s.233 brokerage & commission - 12% (ATL), deducted by the payer"}
    return {"template": f"Punjab Sales Tax 2026 - {abbr}", "sales_tax_rate": 16.0, "income_tax_rate": 1.0,
            "income_tax_basis": "s.154A export of services - 1%, collected by the bank on the foreign remittance"
            if foreign else "check with the accountant"}


def commission_net(commission, sales_tax_rate, inclusive, income_tax_rate):
    """Commission after taxes. inclusive = the agreed commission already contains the sales tax
    (principal pays no tax on top); otherwise the tax is invoiced on top and passed to the authority."""
    commission, st, it = float(commission or 0), float(sales_tax_rate or 0), float(income_tax_rate or 0)
    if inclusive:
        base = commission / (1 + st / 100) if st else commission
        sales_tax, received = commission - base, commission
    else:
        base, sales_tax = commission, commission * st / 100
        received = commission + sales_tax
    income_tax = received * it / 100
    return {"invoice_total": round(received, 2), "sales_tax": round(sales_tax, 2), "income_tax": round(income_tax, 2),
            "net_commission": round(base - income_tax, 2)}
