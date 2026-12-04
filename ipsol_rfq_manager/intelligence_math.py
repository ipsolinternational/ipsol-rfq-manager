"""Deterministic analysis with explicit sample sizes; no external AI service."""
import math
from collections import defaultdict
from statistics import median


def number(value, default=None):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def percentage(numerator, denominator):
    return round(100.0 * numerator / denominator, 2) if denominator else None


def price_trends(rows, deviation_threshold=30):
    """Never compare different legal entities, stock units or document types."""
    groups = defaultdict(list)
    for row in rows:
        rate = number(row.get("base_stock_rate"))
        if rate is None or rate <= 0 or not row.get("stock_uom") or not row.get("base_currency"):
            continue
        key = tuple(row.get(k) for k in ("company", "item_code", "stock_uom", "base_currency", "source_type"))
        groups[key].append(row)
    result = []
    for key, values in sorted(groups.items()):
        values.sort(key=lambda r: (str(r.get("transaction_date") or ""), str(r.get("name") or ""), str(r.get("item_row") or "")))
        latest = values[-1]
        previous = [number(r["base_stock_rate"]) for r in values[:-1]]
        baseline = median(previous) if previous else None
        latest_rate = number(latest["base_stock_rate"])
        deviation = ((latest_rate / baseline - 1) * 100) if baseline and baseline > 0 else None
        result.append(dict(zip(("company", "item_code", "stock_uom", "currency", "source_type"), key),
                           samples=len(values), latest_date=str(latest.get("transaction_date") or ""),
                           latest_document=latest.get("name"), latest_supplier=latest.get("supplier"),
                           latest_rate=latest_rate, previous_median=baseline,
                           lowest_rate=min(number(v["base_stock_rate"]) for v in values),
                           deviation_percent=round(deviation, 2) if deviation is not None else None,
                           clarification_required=deviation is not None and abs(deviation) >= deviation_threshold))
    return result


def supplier_score(metrics):
    """Missing evidence is excluded, not scored as success. Show coverage."""
    dimensions = (("response_rate", .15), ("technical_acceptance", .20),
                  ("on_time_delivery", .25), ("quality_acceptance", .25), ("management_score", .15))
    available = [(name, number(metrics.get(name)), weight) for name, weight in dimensions
                 if number(metrics.get(name)) is not None]
    total_weight = sum(w for _, _, w in available)
    score = sum(max(0, min(100, value)) * weight for _, value, weight in available) / total_weight if total_weight else None
    return {"score": round(score, 2) if score is not None else None,
            "evidence_coverage_percent": round(100 * total_weight),
            "dimensions": [name for name, _, _ in available], "requires_review": True}
