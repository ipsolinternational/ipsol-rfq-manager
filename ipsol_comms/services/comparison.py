"""Opportunity tab "Comparison & Costing": every supplier offer of the case side by
side, technical acceptance per offer, supplier choice per item, and one click
from the chosen suppliers to a costing sheet (and on to the IPSOL landed cost)."""

import frappe
from frappe.utils import cint, flt, getdate, nowdate, strip_html

from ipsol_comms.services.common import safe_scope
from ipsol_comms.services.costing_calc import lowest_offer as lowest
from ipsol_comms.services.common import can_see_pricing
from ipsol_comms.services.costing import QUOTE_CURRENCY, _check, fx, refresh_offers, supplier_quotations

TECH = "custom_ipsol_technical_status"
TECH_NOTE = "custom_ipsol_technical_note"
TECH_STATES = ("", "Acceptable", "Acceptable with Deviation", "Clarification Needed", "Not Acceptable")
REJECTED = "Not Acceptable"
from ipsol_comms.services.costing_calc import TECH_ACCEPTED as ACCEPTED, tech_group  # noqa: E402


def quote_currency(company):
    abbr = frappe.get_cached_value("Company", company, "abbr")
    return QUOTE_CURRENCY.get(abbr) or frappe.get_cached_value("Company", company, "default_currency")


def source_opportunity(doc):
    """IPSOL imports are sourced by the linked NIKEON inquiry: its offers and costing are the source."""
    linked = doc.get("custom_linked_inquiry")
    if linked and (doc.company or "").upper().startswith("IPSOL") and frappe.db.exists("Opportunity", linked):
        return frappe.get_doc("Opportunity", linked)
    return doc


def is_rejected(sq):
    return (sq.get(TECH) or "") == REJECTED


def build(doc):
    src = source_opportunity(doc)
    currency = quote_currency(src.company)
    sqs = supplier_quotations(src.name)
    items = [{"item_code": i.item_code, "item_name": i.item_name, "qty": flt(i.qty), "uom": i.uom,
              "description": strip_html(i.description or i.item_name or "")[:160]} for i in src.items]
    codes = {i["item_code"] for i in items}
    matrix, offers = {}, []
    today = getdate(nowdate())
    for sq in sqs:
        rate = fx(sq.currency, currency)
        quoted, lead = 0, 0
        for it in sq.items:
            if not flt(it.rate) or it.item_code not in codes:
                continue
            cell = matrix.setdefault(it.item_code, {})
            if sq.name in cell:
                continue
            cell[sq.name] = {"rate": flt(it.rate), "rate_q": round(flt(it.rate) * rate, 4),
                             "lead": cint(it.lead_time_days), "qty": flt(it.qty)}
            quoted += 1
            lead = max(lead, cint(it.lead_time_days))
        offers.append({
            "name": sq.name, "supplier": sq.supplier, "docstatus": sq.docstatus,
            "country": frappe.get_cached_value("Supplier", sq.supplier, "country"),
            "currency": sq.currency, "fx": rate, "grand_total": flt(sq.grand_total),
            "total_q": round(flt(sq.grand_total) * rate, 2), "quoted": quoted, "lead": lead,
            "incoterm": " ".join(x for x in (sq.get("incoterm"), sq.get("named_place")) if x),
            "valid_till": str(sq.valid_till) if sq.valid_till else None,
            "expired": bool(sq.valid_till and getdate(sq.valid_till) < today),
            "terms": strip_html(sq.get("terms") or "")[:600],
            "tech": sq.get(TECH) or "", "tech_note": sq.get(TECH_NOTE) or "",
            "group": tech_group(sq.get(TECH) or "")})
    # only technically acceptable offers take part in the choice and the costing
    ok = {o["name"] for o in offers if o["group"] == "acceptable" and o["docstatus"] < 2}
    low = {code: lowest(cells, ok) for code, cells in matrix.items()}
    # cost of each offer for the items it prices, and whether it covers the whole case
    for o in offers:
        o["items_total_q"] = round(sum(matrix[i["item_code"]][o["name"]]["rate_q"] * i["qty"]
                                       for i in items if o["name"] in matrix.get(i["item_code"], {})), 2)
        o["complete"] = o["quoted"] == len(items)
        o["lowest_items"] = sum(1 for v in low.values() if v == o["name"])
    pricing = can_see_pricing()
    cs_fields = ["name", "creation", "currency", "total_cost", "source_supplier"]
    if pricing:
        cs_fields += ["default_margin_percent", "selling_total", "margin_amount", "margin_percent", "quotation", "margin_flag"]
    costings = frappe.get_list("Costing Sheet", filters={"opportunity": src.name},
        fields=cs_fields,
        order_by="creation desc", limit_page_length=50)
    selected = {}
    if costings:
        for line in frappe.get_all("IPSOL Costing Line", filters={"parent": costings[0].name,
                                   "parenttype": "Costing Sheet"}, fields=["item_code", "supplier_quotation"]):
            if line.supplier_quotation:
                selected[line.item_code] = line.supplier_quotation
    quotes = {}
    qnames = [c.quotation for c in costings if c.get("quotation")]
    lcs_fields = ["name", "creation", "currency", "landed_cost", "margin_percent", "quotation", "source_costing_sheet"]
    meta = frappe.get_meta("Landed Cost Sheet")
    lcs_fields = [f for f in lcs_fields if f in ("name", "creation") or meta.has_field(f)]
    landed = [] if not (pricing and frappe.has_permission("Landed Cost Sheet", "read")) else frappe.get_list("Landed Cost Sheet", filters={"opportunity": ["in", list({doc.name, src.name})]},
                             fields=lcs_fields, order_by="creation desc", limit_page_length=50)
    qnames += [x.quotation for x in landed if x.get("quotation")]
    if qnames and frappe.has_permission("Quotation", "read"):
        for q in frappe.get_list("Quotation", filters={"name": ["in", qnames]},
                                 fields=["name", "docstatus", "status", "grand_total", "currency"]):
            quotes[q.name] = q
    return {"opportunity": doc.name, "source": src.name, "source_company": src.company,
            "via_nikeon": src.name != doc.name, "is_ipsol": (doc.company or "").upper().startswith("IPSOL"),
            "currency": currency, "items": items, "offers": offers, "matrix": matrix, "lowest": low,
            "selected": selected, "costings": costings, "landed": landed, "quotations": quotes,
            "tech_states": TECH_STATES[1:], "pricing": pricing}


@frappe.whitelist()
def case_comparison(opportunity):
    return build(safe_scope("Opportunity", opportunity))


@frappe.whitelist(methods=["POST"])
def set_technical(supplier_quotation, status, note=None):
    if status not in TECH_STATES:
        frappe.throw("Invalid technical status")
    sq = _check("Supplier Quotation", supplier_quotation, "read")
    if not frappe.has_permission("Supplier Quotation", "write", doc=sq) and \
            not frappe.has_permission("Opportunity", "write"):
        frappe.throw("Not permitted", frappe.PermissionError)
    # allowed on submitted offers too: it is an evaluation, not part of the price
    frappe.db.set_value("Supplier Quotation", sq.name, {TECH: status, TECH_NOTE: note or ""},
                        update_modified=False)
    return status


@frappe.whitelist(methods=["POST"])
def costing_from_selection(opportunity, selection, margin=None, new_revision=0):
    """selection = {item_code: supplier_quotation}. Updates the case's latest costing
    sheet while it has no quotation yet; otherwise starts the next revision."""
    from ipsol_comms.services.costing import make_costing_sheet

    doc = safe_scope("Opportunity", opportunity)
    src = source_opportunity(doc)
    choice = frappe.parse_json(selection) or {}
    allowed = {sq.name: sq for sq in supplier_quotations(src.name)}
    for item, sq in choice.items():
        if sq and sq not in allowed:
            frappe.throw(f"{sq} is not an offer for this case.")
        if sq and tech_group(allowed[sq].get(TECH) or "") != "acceptable":
            frappe.throw(f"{sq} ({allowed[sq].supplier}) is not marked technically acceptable. "
                         "Evaluate it first: only acceptable offers go into the costing.")
    latest = frappe.get_all("Costing Sheet", filters={"opportunity": src.name},
                            order_by="creation desc", pluck="name", limit=1)
    reuse = latest and not cint(new_revision)
    if reuse:
        q = frappe.db.get_value("Costing Sheet", latest[0], "quotation")
        if q and frappe.db.exists("Quotation", {"name": q, "docstatus": ["<", 2]}):
            reuse = False
    name = latest[0] if reuse else make_costing_sheet(src.name, new_revision=1)
    cs = _check("Costing Sheet", name)
    if not can_see_pricing():
        margin = None  # cost-only users never set margins
    if margin not in (None, ""):
        cs.default_margin_percent = flt(margin)
    cs.source_supplier_quotation = None
    for line in cs.lines:
        if choice.get(line.item_code):
            line.supplier_quotation = choice[line.item_code]
        if margin not in (None, ""):
            line.margin_percent = flt(margin)
    refresh_offers(cs)
    cs.save()
    return {"costing_sheet": cs.name, "updated": bool(reuse)}
