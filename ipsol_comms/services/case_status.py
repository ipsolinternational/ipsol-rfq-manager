"""Case status rules for an Opportunity (one inquiry = one case).

Pure logic, no Frappe imports, so it can be unit-tested. services/cases.py
collects the facts from the documents and stores the result.

The status only moves forward through STAGES as employees create, submit or
send the next document. Exit statuses (Lost, Dropped / No Bid, On Hold) are
set by hand with a reason; Offer Expired is set automatically. A later
forward step (for example a Sales Order after "Lost") reopens the case.
"""

import re


def case_no_from_opportunity(opportunity):
    """CRM-OPP-2026-00120 -> 2026-00120 (its PI is PI-2026-00120, its CI CI-2026-00120)."""
    match = re.search(r"(\d{4})-(\d+)$", opportunity or "")
    if match:
        return f"{match.group(1)}-{match.group(2)}"
    return re.sub(r"^[A-Za-z]+-[A-Za-z]+-", "", opportunity or "") or None


STAGES = (
    "New Inquiry",          # 1 Opportunity created
    "Under Review",         # 2 owner, customer RFQ no. and deadline present
    "Under RFQ",            # 3 RFQ submitted to suppliers
    "Quotations Receiving", # 4 first supplier offer recorded
    "Comparison Ready",     # 5 all suppliers answered, or supplier deadline passed with offers
    "Awaiting Approval",    # 6 quotation with its costing sent to Ahmad Ali
    "Offer Submitted",      # 7 quotation approved (submitted), ready to send
    "Under Negotiation",    # 8 customer replied after the offer, or a revised offer
    "PO Received (Won)",    # 9 Sales Order submitted
    "Purchase Ordered",     # 10 Purchase Order submitted
    "Shipped / In Transit", # 11 Shipment File shipped (Phase 4)
    "Delivered",            # 12 Delivery Note submitted
    "Invoiced",             # 13 Sales Invoice submitted
    "Closed - Paid",        # 14 invoices fully paid
)
MANUAL_EXITS = ("Lost", "Dropped / No Bid", "On Hold")
EXPIRED = "Offer Expired"
ALL_STATUSES = STAGES + MANUAL_EXITS + (EXPIRED,)
FINAL = {"Closed - Paid", "Lost", "Dropped / No Bid"}


def rank_of(status):
    return STAGES.index(status) + 1 if status in STAGES else 0


def stage_rank(f):
    """Highest stage the documents prove. `f` is a dict of facts."""
    rank = 1
    if f.get("has_owner") and f.get("has_rfq_no") and f.get("has_deadline"):
        rank = 2
    if f.get("rfqs_submitted"):
        rank = 3
    if f.get("offers"):
        rank = 4
    if f.get("offers") and f.get("comparison_ready"):
        rank = 5
    if f.get("awaiting_approval"):
        rank = max(rank, 6)
    if f.get("quotes_submitted"):
        rank = 7
    if f.get("quotes_submitted") and f.get("negotiation"):
        rank = 8
    for key, value in (("so_submitted", 9), ("po_submitted", 10), ("shipped", 11),
                       ("delivered", 12), ("invoiced", 13)):
        if f.get(key):
            rank = max(rank, value)
    if f.get("invoiced") and f.get("paid"):
        rank = 14
    return rank


def decide(f):
    """Return (rank, status) for the facts, applying exits."""
    # a stage confirmed from emails (work done outside ERPNext) is a floor the documents can pass
    rank = max(stage_rank(f), int(f.get("manual_floor") or 0))
    exit_status = f.get("manual_exit")
    if exit_status in MANUAL_EXITS and rank <= int(f.get("manual_exit_rank") or 0):
        return rank, exit_status
    if f.get("erp_lost") and rank < 9:
        return rank, "Lost"
    # Owner rule (02-01-2027): an offer past its validity stays Offer Submitted / Under
    # Negotiation; validity is revalidated at PO issuance, so no automatic "Offer Expired".
    return rank, STAGES[rank - 1]


def comparison_ready(rows, deadline_passed):
    """rows: [(response_status, quote_status)] for one submitted RFQ."""
    if not rows:
        return False
    answered = [r for r in rows
                if (r[0] and r[0] != "Awaiting Reply") or (r[1] == "Received")]
    return len(answered) == len(rows) or bool(deadline_passed)


def case_item_codes(item_codes, case_no):
    """Pure: the case's own item codes (made for this case, e.g. VLV-0156-01 or NGT-0137-271
    for case 2026-00156 / 2026-00137). A PO holding one of them belongs to this case."""
    m = re.search(r"-(\d+)$", case_no or "")
    if not m:
        return []
    seq = m.group(1)[-4:].zfill(4)
    return [c for c in item_codes or [] if re.search(r"(^|-)" + seq + r"-\d+$", c or "")]
