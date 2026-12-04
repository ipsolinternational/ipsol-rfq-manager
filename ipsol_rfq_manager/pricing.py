"""Deterministic procurement arithmetic. No network, database or paid AI dependency.

Amounts are in the selected quotation currency; quantities are selling UOM quantities.
Recoverable taxes are tracked as cash requirements but excluded from landed cost.
"""
from decimal import Decimal, InvalidOperation


def number(value, label="Value", minimum=None, maximum=None):
    try:
        result = Decimal(str(value if value not in (None, "") else 0))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{label} must be a number.") from None
    if not result.is_finite():
        raise ValueError(f"{label} must be finite.")
    if minimum is not None and result < Decimal(str(minimum)):
        raise ValueError(f"{label} must be at least {minimum}.")
    if maximum is not None and result > Decimal(str(maximum)):
        raise ValueError(f"{label} must be at most {maximum}.")
    return result


def allocation_weights(rows, basis):
    if basis not in ("value", "quantity", "weight", "volume"):
        raise ValueError("Allocation basis must be value, quantity, weight or volume.")
    weights = []
    for row in rows:
        qty = number(row["qty"], "Quantity", minimum="0.000000001")
        key = {"value": "converted_rate", "weight": "weight_per_unit", "volume": "volume_per_unit"}.get(basis)
        unit = number(row.get(key), f"{basis.title()} per unit", minimum=0) if key else Decimal(1)
        if basis in ("weight", "volume") and unit <= 0:
            raise ValueError(f"Enter a positive {basis} for every selected item before allocating by {basis}.")
        weights.append(qty * unit)
    if not weights or sum(weights) <= 0:
        raise ValueError("Allocation requires positive selected quantities and values.")
    return weights


def allocate(amount, weights):
    """Allocate without losing a residual cent to per-line rounding."""
    total = number(amount, "Expense", minimum=0)
    denominator = sum(weights)
    if denominator <= 0:
        raise ValueError("Allocation basis must be positive.")
    result = [(total * w / denominator).quantize(Decimal("0.000000001")) for w in weights]
    result[-1] += total - sum(result)
    return result


def cost_rows(rows, expenses=None, basis="value", profit_method="markup", percentage=20,
              overrides=None, discount_pct=0, risk_pct=0, commission_pct=0):
    """Return a complete audit calculation, including cash flow and net profit.

    Expense records: {category, amount, supplier(optional), recoverable(bool)}.
    Per-item duty_pct is a user supplied estimated rate, never a statutory lookup.
    Commission is a percentage of discounted sales; prices are grossed up to
    preserve the requested markup/margin after commission and discount.
    """
    if not rows:
        raise ValueError("Select at least one supplier item.")
    if profit_method not in ("markup", "margin"):
        raise ValueError("Profit method must be markup or margin.")
    default = number(percentage, "Profit percentage", 0, 100 if profit_method == "markup" else 99)
    discount = number(discount_pct, "Discount", 0, 99) / 100
    risk = number(risk_pct, "Contingency / exchange risk", 0, 100) / 100
    commission = number(commission_pct, "Commission", 0, 99) / 100
    overrides = overrides or {}
    calculated = []
    for row in rows:
        entry = dict(row)
        entry["qty"] = number(row["qty"], "Quantity", "0.000000001")
        entry["converted_rate"] = number(row["converted_rate"], "Converted purchase rate", "0.000000001")
        entry["purchase_amount"] = entry["qty"] * entry["converted_rate"]
        entry["allocated_expenses"] = number(row.get("source_landed_expense"), "Source landed expense", minimum=0)
        entry["recoverable_tax"] = Decimal(0)
        entry["duty_amount"] = entry["purchase_amount"] * number(row.get("duty_pct"), "Estimated duty", 0, 1000) / 100
        calculated.append(entry)
    weights = allocation_weights(calculated, basis)
    for expense in expenses or []:
        chosen = [i for i, row in enumerate(calculated) if not expense.get("supplier") or row["supplier"] == expense["supplier"]]
        if not chosen:
            raise ValueError("An expense supplier has no selected items.")
        pieces = allocate(expense.get("amount"), [weights[i] for i in chosen])
        key = "recoverable_tax" if expense.get("recoverable") else "allocated_expenses"
        for i, amount in zip(chosen, pieces):
            calculated[i][key] += amount
    for row in calculated:
        row["risk_amount"] = (row["purchase_amount"] + row["allocated_expenses"] + row["duty_amount"]) * risk
        row["landed_amount"] = row["purchase_amount"] + row["allocated_expenses"] + row["duty_amount"] + row["risk_amount"]
        row["landed_rate"] = row["landed_amount"] / row["qty"]
        pct = number(overrides.get(row["item_row"], default), "Item profit percentage", 0, 100 if profit_method == "markup" else 99) / 100
        if profit_method == "margin" and pct + commission >= 1:
            raise ValueError("Margin plus commission must be less than 100 percent.")
        row["net_selling_amount"] = (row["landed_amount"] / (1 - pct - commission)
                                     if profit_method == "margin" else row["landed_amount"] * (1 + pct) / (1 - commission))
        row["selling_rate"] = row["net_selling_amount"] / (1 - discount) / row["qty"]
        row["commission_amount"] = row["net_selling_amount"] * commission
        row["profit_amount"] = row["net_selling_amount"] - row["commission_amount"] - row["landed_amount"]
        row["margin_pct"] = row["profit_amount"] / row["net_selling_amount"] * 100
        row["profit_percentage"] = pct * 100
    totals = {key: sum(row[key] for row in calculated) for key in (
        "purchase_amount", "allocated_expenses", "recoverable_tax", "duty_amount", "risk_amount",
        "landed_amount", "net_selling_amount", "commission_amount", "profit_amount")}
    totals["margin_pct"] = totals["profit_amount"] / totals["net_selling_amount"] * 100
    totals["cash_requirement"] = totals["landed_amount"] + totals["recoverable_tax"]
    return {"rows": calculated, "totals": totals, "allocation_basis": basis, "profit_method": profit_method,
            "discount_pct": discount * 100, "risk_pct": risk * 100, "commission_pct": commission * 100}


def target_price(target, percentage, profit_method="margin", commission_pct=0):
    target = number(target, "Target selling price", "0.000000001")
    pct = number(percentage, "Profit percentage", 0, 100 if profit_method == "markup" else 99) / 100
    commission = number(commission_pct, "Commission", 0, 99) / 100
    net = target * (1 - commission)
    if profit_method not in ("markup", "margin") or (profit_method == "margin" and pct + commission >= 1):
        raise ValueError("Use a valid profit method and a margin plus commission below 100 percent.")
    maximum_cost = net / (1 + pct) if profit_method == "markup" else target * (1 - pct - commission)
    return {"target_selling_price": float(target), "maximum_landed_cost": float(maximum_cost),
            "commission": float(target * commission), "profit": float(net - maximum_cost)}


def remaining_stock(source_qty, conversion_factor, reserved_stock, requested_qty=None):
    source = number(source_qty, "Source quantity", 0) * number(conversion_factor, "UOM factor", "0.000000001")
    remaining = max(Decimal(0), source - number(reserved_stock, "Reserved quantity", 0))
    if requested_qty is not None:
        wanted = number(requested_qty, "Order quantity", "0.000000001") * number(conversion_factor, "UOM factor", "0.000000001")
        if wanted - remaining > Decimal("0.000001"):
            raise ValueError("Requested quantity exceeds the unreserved source quantity.")
        remaining = wanted
    return remaining / number(conversion_factor, "UOM factor", "0.000000001")


def json_numbers(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: json_numbers(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_numbers(v) for v in value]
    return value
