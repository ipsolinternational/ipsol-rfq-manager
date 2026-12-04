"""Deterministic operations calculations; independent of a Frappe site."""
from datetime import date
from decimal import Decimal, InvalidOperation


def number(value, label="Amount", *, positive=False):
    try:
        result = Decimal(str(0 if value in (None, "") else value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{label} must be a number.") from exc
    if not result.is_finite() or result < 0 or (positive and result <= 0):
        raise ValueError(f"{label} must be {'positive' if positive else 'non-negative'} and finite.")
    return result


def delay_costs(expected_delivery, actual_delivery, free_until, cleared_on,
                penalty_per_day=0, demurrage_per_day=0, cap=0, as_of=None):
    def day(value):
        return date.fromisoformat(str(value)[:10]) if value else None
    now = day(as_of) or date.today()
    due, delivered, free, cleared = map(day, (expected_delivery, actual_delivery, free_until, cleared_on))
    late_days = max(0, ((delivered or now) - due).days) if due else 0
    storage_days = max(0, ((cleared or now) - free).days) if free else 0
    penalty = number(penalty_per_day) * late_days
    cap = number(cap)
    if cap:
        penalty = min(cap, penalty)
    return dict(delay_days=late_days, storage_days=storage_days,
                penalty_estimate=float(penalty),
                demurrage_estimate=float(number(demurrage_per_day) * storage_days))


def validate_quantities(qty, received, rejected, available=None):
    qty = number(qty, "Shipment quantity", positive=True)
    received = number(received, "Accepted quantity")
    rejected = number(rejected, "Rejected quantity")
    if received + rejected > qty:
        raise ValueError("Accepted plus rejected quantity cannot exceed the shipment quantity.")
    if available is not None and qty > number(available, "Unallocated order quantity") + Decimal("0.000001"):
        raise ValueError("Shipment quantity exceeds the unallocated order quantity.")
    return qty, received, rejected


def normalize_reference(value):
    """Whitespace/case normalisation, never a broad digit-only reference match."""
    return " ".join(str(value or "").split()).casefold()


def intercompany_profit(transfer, source_cost, source_expenses, fx,
                       landed_expenses, customer_net_total=None):
    transfer, source_cost, source_expenses, landed_expenses = (
        number(v) for v in (transfer, source_cost, source_expenses, landed_expenses)
    )
    fx = number(fx, "Transfer exchange rate", positive=True)
    buying_transfer = transfer * fx
    return dict(transfer_total=float(transfer), buying_transfer_total=float(buying_transfer),
                selling_estimated_profit=float(transfer - source_cost - source_expenses),
                buying_estimated_profit=None if customer_net_total is None else
                float(number(customer_net_total) - buying_transfer - landed_expenses))
