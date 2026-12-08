"""Payment term -> mapping document, and advance arithmetic (pure Python)."""


def flt(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


PAYMENT_DOCTYPE = {
    "LC at Sight": "Letter of Credit", "LC Usance": "Letter of Credit",
    "CAD (D/P at Sight)": "CAD Collection",
    "100% Advance (TT)": "Advance Payment", "Advance + Balance before Shipment": "Advance Payment",
    "100% Advance at Material Readiness": "Advance Payment",
}
FULL_ADVANCE = ("100% Advance (TT)", "100% Advance at Material Readiness")
AT_READINESS = "100% Advance at Material Readiness"
ORDER_LINK = {"Letter of Credit": "custom_letter_of_credit", "CAD Collection": "custom_cad_collection",
              "Advance Payment": "custom_advance_payment"}


def advance_figures(order_amount, advance_percent, advance_received=0, balance_received=0):
    """(advance_amount, balance_amount, outstanding, status) - pure, unit-tested."""
    order_amount, pct = flt(order_amount), flt(advance_percent)
    advance = round(order_amount * pct / 100.0, 2)
    balance = round(order_amount - advance, 2)
    received = flt(advance_received) + flt(balance_received)
    outstanding = round(max(order_amount - received, 0), 2)
    if order_amount and outstanding <= 0.005:
        status = "Fully Paid"
    elif flt(advance_received) + 0.005 >= advance and advance:
        status = "Balance Due" if balance > 0 else "Fully Paid"
    else:
        status = "Awaiting Advance"
    return advance, balance, outstanding, status
