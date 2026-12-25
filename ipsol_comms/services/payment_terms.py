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
    "Partial Advance + Balance against Copy Documents": "Advance Payment", "Advance + LC": "Letter of Credit",
    "D/A (Documents against Acceptance)": "CAD Collection",
}
LC_METHODS = ("LC at Sight", "LC Usance", "Advance + LC")
# Payment Term (dropdown on Quotation and Sales Order) -> printed wording
PAYMENT_TEXT = {
    "100% Advance (TT)": "100% advance by TT with the purchase order",
    "100% Advance at Material Readiness": "100% advance by TT when the material is ready for dispatch",
    "Advance + Balance before Shipment": "Advance by TT with the purchase order; balance by TT before shipment",
    "CAD (D/P at Sight)": "Cash against documents (D/P at sight) through bank",
    "LC at Sight": "Irrevocable letter of credit at sight",
    "LC Usance": "Irrevocable usance letter of credit",
    "30 Days Net": "30 days net from date of delivery / invoice",
    "Open Account": "Open account as agreed",
    "Partial Advance + Balance against Copy Documents": "Advance by TT with the purchase order; balance by TT against copy of shipping documents",
    "TT against Copy Documents": "100% by TT against copy of shipping documents",
    "D/A (Documents against Acceptance)": "Documents against acceptance through bank",
    "Advance + LC": "Advance by TT with the purchase order; balance by irrevocable letter of credit",
    "60 Days Net": "60 days net from date of delivery / invoice",
    "90 Days Net": "90 days net from date of delivery / invoice",
    "Bank Guarantee / SBLC": "Payment secured by bank guarantee / standby letter of credit",
    "Cheque / Pay Order": "By cheque / pay order on delivery",
    "Cash": "Cash on delivery",
    "Cheque against Delivery": "By crossed cheque / pay order against delivery",
    "Credit as per PO": "Credit as per purchase order terms, from date of delivery / invoice",
}
PAYMENT_TERMS = tuple(PAYMENT_TEXT)


def payment_text(term, current_text):
    """New printed text for a picked term; keeps wording someone typed by hand."""
    if not term or term not in PAYMENT_TEXT:
        return current_text
    automatic = set(PAYMENT_TEXT.values()) | {"", "As agreed"}
    return PAYMENT_TEXT[term] if (current_text or "").strip() in automatic else current_text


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


def fill_order_text(doc, method=None):
    """Purchase Order: printed supplier payment terms follow the chosen method (hand-typed text kept)."""
    if doc.docstatus == 0 and doc.meta.has_field("custom_payment_terms_text"):
        doc.custom_payment_terms_text = payment_text(doc.get("custom_payment_method"),
                                                     doc.get("custom_payment_terms_text"))
