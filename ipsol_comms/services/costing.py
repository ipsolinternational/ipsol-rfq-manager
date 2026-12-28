"""Costing Sheet: supplier offers -> landed cost -> margin -> Quotation."""

import frappe
from frappe.utils import cint, flt, nowdate

from ipsol_comms.services.costing_calc import compute, next_revision

QUOTE_CURRENCY = {"NGT": "USD"}          # NIKEON quotes in USD; others use company currency
COST_FIELDS = ("freight_cost", "documentation_cost", "insurance_cost", "inspection_cost",
               "bank_charges", "other_cost")


# ------------------------------------------------------------------ naming
def case_revision_name(prefix, doctype, opportunity):
    """PREFIX-2026-00120-Rnn, the next free revision; the Opportunity row is
    locked while the number is picked so two users never get the same one."""
    case_no = frappe.db.get_value("Opportunity", opportunity, "custom_case_no") if opportunity else None
    if not case_no:
        return None, None
    frappe.db.sql("select name from `tabOpportunity` where name=%s for update", opportunity)
    base = f"{prefix}-{case_no}"
    names = frappe.get_all(doctype, filters={"name": ["like", f"{base}-R%"]}, pluck="name")
    revision = next_revision(names, base)
    name = f"{base}-R{revision:02d}"
    while frappe.db.exists(doctype, name):
        revision += 1
        name = f"{base}-R{revision:02d}"
    return name, revision


def name_costing_sheet(doc):
    name, _ = case_revision_name("CST", "Costing Sheet", doc.opportunity)
    if not name:
        from frappe.model.naming import make_autoname
        name = make_autoname("CST-.YYYY.-.#####", doc=doc)
    doc.name = name


# ------------------------------------------------------------- calculation
def calculate(doc):
    if doc.opportunity:
        opp = frappe.db.get_value("Opportunity", doc.opportunity,
                                  ["custom_case_no", "company", "customer_name", "party_name"], as_dict=True) or {}
        doc.case_no = opp.get("custom_case_no")
        # the case's company always wins: a sheet opened from "New" otherwise
        # keeps the user's default company (IPSOL) for a NIKEON inquiry
        doc.company = opp.get("company") or doc.company
        doc.customer_name = opp.get("customer_name") or opp.get("party_name")
    apply_source_offer(doc)
    fill_line_details(doc)
    for line in doc.lines:
        if line.supplier_quotation and not flt(line.supplier_rate) \
                and frappe.db.exists("Supplier Quotation", line.supplier_quotation):
            sq = frappe.get_doc("Supplier Quotation", line.supplier_quotation)
            item = next((i for i in sq.items if i.item_code == line.item_code), None)
            if item:
                _apply_offer(line, sq, item, doc.currency)
    lines = [row.as_dict() for row in doc.lines]
    totals = compute(lines, {k: doc.get(k) for k in COST_FIELDS},
                     charge_freight_separately=cint(doc.charge_freight_separately),
                     default_margin=flt(doc.default_margin_percent or 15),
                     freight_charged=doc.freight_charged or None)
    for row, values in zip(doc.lines, lines):
        for key in ("supplier_amount", "exchange_rate", "cost_amount", "extra_cost", "landed_cost",
                    "selling_rate", "selling_amount", "margin_amount", "margin_flag"):
            row.set(key, values[key])
        row.applied_margin = values["applied_margin"]
    doc.total_supplier_cost = totals["supplier_cost"]
    doc.total_extra_cost = totals["extra_cost"]
    doc.total_landed_cost = totals["landed_cost"]
    doc.selling_total = totals["selling_total"]
    doc.total_freight_charged = totals["freight_charged"]
    doc.offer_total = totals["offer_total"]
    doc.total_cost = totals["total_cost"]
    doc.margin_amount = totals["margin_amount"]
    doc.margin_percent = totals["margin_percent"]
    flags = []
    if totals["flagged_lines"]:
        flags.append(f"{totals['flagged_lines']} line(s) outside 10-100%")
    if totals["margin_flag"]:
        flags.append(f"Overall margin {totals['margin_flag'].lower()}")
    doc.margin_flag = "; ".join(flags) or "OK (10-100%)"
    used = {row.supplier_quotation for row in doc.lines if row.supplier_quotation}
    for offer in doc.offers:
        offer.used = 1 if offer.supplier_quotation in used else 0


# --------------------------------------------------------- supplier offers
_rates = {}


def fx(from_currency, to_currency):
    if not from_currency or not to_currency or from_currency == to_currency:
        return 1.0
    key = (from_currency, to_currency, nowdate())
    if key not in _rates:
        from erpnext.setup.utils import get_exchange_rate
        _rates[key] = flt(get_exchange_rate(from_currency, to_currency, nowdate())) or 0.0
    return _rates[key]


def _tech_rejected(sq, sqs=None):
    """Offers marked technically not acceptable are never auto-picked as cheapest.
    Once any offer of the case is marked acceptable, only acceptable offers are picked."""
    status = sq.get("custom_ipsol_technical_status") or ""
    if status == "Not Acceptable":
        return True
    if sqs and any((x.get("custom_ipsol_technical_status") or "") in ACCEPTED for x in sqs):
        return status not in ACCEPTED
    return False


ACCEPTED = ("Acceptable", "Acceptable with Deviation")


def supplier_quotations(opportunity):
    rfqs = frappe.get_all("Request for Quotation", filters={"opportunity": opportunity, "docstatus": ["<", 2]},
                          pluck="name")
    names = set(frappe.get_all("Supplier Quotation",
                               filters={"opportunity": opportunity, "docstatus": ["<", 2]}, pluck="name"))
    if rfqs:
        names |= set(frappe.get_all("Supplier Quotation Item",
                                    filters={"request_for_quotation": ["in", rfqs], "docstatus": ["<", 2]},
                                    pluck="parent"))
    return [frappe.get_doc("Supplier Quotation", n) for n in sorted(names)]


def _offer_rows(sqs, quote_currency):
    rows = []
    for sq in sqs:
        lead = max([cint(i.lead_time_days) for i in sq.items] or [0])
        rows.append({
            "supplier": sq.supplier, "supplier_quotation": sq.name,
            "incoterm": " ".join(x for x in (sq.get("incoterm"), sq.get("named_place")) if x),
            "currency": sq.currency, "total_price": flt(sq.grand_total),
            "total_in_quote_currency": round(flt(sq.grand_total) * fx(sq.currency, quote_currency), 2),
            "lead_time": f"{lead} days" if lead else "", "items_quoted": len(sq.items),
            "valid_till": sq.valid_till,
        })
    return sorted(rows, key=lambda r: r["total_in_quote_currency"] or 10 ** 12)


def _apply_offer(line, sq, item, quote_currency):
    line.supplier = sq.supplier
    line.supplier_quotation = sq.name
    line.supplier_incoterm = " ".join(x for x in (sq.get("incoterm"), sq.get("named_place")) if x)
    line.supplier_currency = sq.currency
    line.supplier_rate = flt(item.rate)
    line.exchange_rate = fx(sq.currency, quote_currency)
    if cint(item.lead_time_days) and not line.delivery:
        weeks = max(1, round(cint(item.lead_time_days) / 7))
        line.delivery = f"{weeks} WEEKS"


def apply_source_offer(doc):
    """Costing Sheet with a source offer: every line that offer quotes uses it
    (lines it does not quote keep their own supplier)."""
    source = doc.get("source_supplier_quotation")
    if not source:
        doc.source_supplier = None
        return
    if not frappe.db.exists("Supplier Quotation", {"name": source, "docstatus": ["<", 2]}):
        frappe.throw(f"Supplier Quotation {source} is cancelled or missing.")
    sq = frappe.get_doc("Supplier Quotation", source)
    if doc.opportunity and sq.name not in {s.name for s in supplier_quotations(doc.opportunity)}:
        frappe.throw(f"{source} is not an offer for this case.")
    doc.source_supplier = sq.supplier
    matched = 0
    for line in doc.lines:
        item = next((i for i in sq.items if i.item_code == line.item_code and flt(i.rate)), None)
        if item:
            matched += 1
            if line.supplier_quotation != sq.name or flt(line.supplier_rate) != flt(item.rate):
                _apply_offer(line, sq, item, doc.currency)
    if doc.lines and not matched:
        frappe.throw(f"{sq.supplier} ({source}) has no price for any item of this costing.")


def fill_line_details(doc):
    """A line needs only the item: description, UOM and qty come from the item
    (or the Opportunity), and a line with no supplier gets the cheapest offer."""
    opp_items = {}
    if doc.opportunity:
        for it in frappe.get_all("Opportunity Item", filters={"parent": doc.opportunity},
                                 fields=["item_code", "qty", "uom", "description"]):
            opp_items.setdefault(it.item_code, it)
    need_offer = []
    for line in doc.lines:
        if not line.item_code:
            continue
        item = frappe.get_cached_value("Item", line.item_code, ["description", "item_name", "stock_uom"],
                                       as_dict=True) or {}
        opp = opp_items.get(line.item_code) or {}
        line.uom = line.uom or opp.get("uom") or item.get("stock_uom") or "Nos"
        line.description = line.description or opp.get("description") or item.get("description") \
            or item.get("item_name")
        if not flt(line.qty):
            line.qty = flt(opp.get("qty")) or 1
        if not line.supplier_quotation:
            need_offer.append(line)
    if need_offer and doc.opportunity:
        sqs = supplier_quotations(doc.opportunity)
        for line in need_offer:
            candidates = [(flt(i.rate) * fx(sq.currency, doc.currency), sq, i) for sq in sqs for i in sq.items
                          if i.item_code == line.item_code and flt(i.rate) and not _tech_rejected(sq, sqs)]
            if candidates:
                chosen = min(candidates, key=lambda c: c[0])
                _apply_offer(line, chosen[1], chosen[2], doc.currency)


def _lines_from_opportunity(doc):
    """A sheet without lines (opened from "New" rather than Create Costing)
    gets one line per Opportunity item."""
    if doc.lines or not doc.opportunity:
        return
    for item in frappe.get_doc("Opportunity", doc.opportunity).items:
        doc.append("lines", {"item_code": item.item_code, "description": item.description or item.item_name,
                             "qty": item.qty, "uom": item.uom})


def prepare_new(doc):
    """before_insert: same starting point as the Create Costing button."""
    if not doc.opportunity:
        return
    company = frappe.db.get_value("Opportunity", doc.opportunity, "company")
    if company:
        doc.company = company
    _lines_from_opportunity(doc)
    if doc.lines and not any(line.supplier_quotation for line in doc.lines):
        refresh_offers(doc)


def refresh_offers(doc):
    """Reload all offers; each line keeps its chosen offer, otherwise the cheapest."""
    _lines_from_opportunity(doc)
    sqs = supplier_quotations(doc.opportunity)
    doc.set("offers", [])
    for row in _offer_rows(sqs, doc.currency):
        doc.append("offers", row)
    by_name = {sq.name: sq for sq in sqs}
    for line in doc.lines:
        candidates = []
        for sq in sqs:
            if _tech_rejected(sq, sqs) and sq.name != line.supplier_quotation:
                continue
            for item in sq.items:
                if item.item_code == line.item_code and flt(item.rate):
                    candidates.append((flt(item.rate) * fx(sq.currency, doc.currency), sq, item))
        if not candidates:
            continue
        chosen = None
        if line.supplier_quotation in by_name:
            chosen = next((c for c in candidates if c[1].name == line.supplier_quotation), None)
        chosen = chosen or min(candidates, key=lambda c: c[0])
        _apply_offer(line, chosen[1], chosen[2], doc.currency)


# ------------------------------------------------------------ user actions
def _check(doctype, name, perm="write"):
    doc = frappe.get_doc(doctype, name)
    if not frappe.has_permission(doctype, perm, doc=doc):
        frappe.throw("Not permitted", frappe.PermissionError)
    return doc


@frappe.whitelist()
def make_costing_sheet(opportunity, new_revision=0):
    """One click from the Opportunity: lines, offers and cheapest suppliers filled.
    Opens the case's latest costing if there is one (no duplicates)."""
    opp = _check("Opportunity", opportunity, "read")
    if not cint(new_revision):
        latest = frappe.get_all("Costing Sheet", filters={"opportunity": opportunity},
                                order_by="creation desc", pluck="name", limit=1)
        if latest:
            return latest[0]
    if not frappe.has_permission("Costing Sheet", "create"):
        frappe.throw("Not permitted", frappe.PermissionError)
    abbr = frappe.db.get_value("Company", opp.company, "abbr")
    currency = QUOTE_CURRENCY.get(abbr) or frappe.get_cached_value("Company", opp.company, "default_currency")
    doc = frappe.new_doc("Costing Sheet")
    doc.update({"opportunity": opp.name, "company": opp.company, "currency": currency,
                "charge_freight_separately": 1 if abbr == "NGT" else 0,
                "incoterm": "CFR" if abbr == "NGT" else ("FOR" if frappe.db.exists("Incoterm", "FOR") else None),
                "named_place": "Karachi" if abbr == "NGT" else None,
                "default_margin_percent": 15})
    for item in opp.items:
        doc.append("lines", {"item_code": item.item_code, "description": item.description or item.item_name,
                             "qty": item.qty, "uom": item.uom})
    refresh_offers(doc)
    doc.insert()
    return doc.name


@frappe.whitelist()
def reload_offers(costing_sheet):
    doc = _check("Costing Sheet", costing_sheet)
    refresh_offers(doc)
    doc.save()
    return doc.name


@frappe.whitelist()
def make_quotation(costing_sheet):
    """One click from the costing: a draft Quotation with all prices and terms."""
    cs = _check("Costing Sheet", costing_sheet)
    if cs.quotation and frappe.db.exists("Quotation", {"name": cs.quotation, "docstatus": ["<", 2]}):
        return cs.quotation
    if not cs.lines:
        frappe.throw("Add costing lines first.")
    from erpnext.crm.doctype.opportunity.opportunity import make_quotation as erp_make_quotation
    from erpnext.setup.utils import get_exchange_rate

    qtn = erp_make_quotation(cs.opportunity)
    company_currency = frappe.get_cached_value("Company", cs.company, "default_currency")
    rate = 1.0 if cs.currency == company_currency else flt(
        get_exchange_rate(cs.currency, company_currency, nowdate())) or 1.0
    qtn.update({"currency": cs.currency, "conversion_rate": rate, "price_list_currency": cs.currency,
                "plc_conversion_rate": 1.0, "ignore_pricing_rule": 1, "incoterm": cs.incoterm,
                "named_place": cs.named_place, "custom_shipment_mode": cs.shipment_mode,
                "custom_freight_amount": cs.total_freight_charged, "custom_costing_sheet": cs.name,
                "custom_source_supplier_quotation": cs.get("source_supplier_quotation"),
                "custom_source_supplier": cs.get("source_supplier")})
    qtn.set("items", [])
    for line in cs.lines:
        qtn.append("items", {"item_code": line.item_code, "qty": line.qty,
                             "uom": line.uom or frappe.get_cached_value("Item", line.item_code, "stock_uom"),
                             "description": line.description, "rate": line.selling_rate,
                             "price_list_rate": line.selling_rate, "customer_item_code": line.customer_item_code,
                             "custom_delivery": line.delivery})
    qtn.insert()
    cs.db_set("quotation", qtn.name)
    return qtn.name


def sync_quotation_source(qtn):
    """Quotation before_validate: a new source offer picked on the quotation is
    written to its costing sheet (recalculated with the margin) and the item
    prices are taken back from it."""
    source = qtn.get("custom_source_supplier_quotation") or None
    if qtn.docstatus != 0 or not qtn.meta.has_field("custom_source_supplier_quotation"):
        return
    if not qtn.get("custom_costing_sheet"):
        if source:
            frappe.throw("Create the costing sheet first (Create Costing): the source offer's prices "
                         "and margin come from it.")
        return
    cs = frappe.get_doc("Costing Sheet", qtn.custom_costing_sheet)
    if (cs.get("source_supplier_quotation") or None) == source and not qtn.has_value_changed(
            "custom_source_supplier_quotation"):
        return
    if (cs.get("source_supplier_quotation") or None) != source:
        cs.source_supplier_quotation = source
        cs.save()
    qtn.custom_source_supplier = cs.get("source_supplier") if source else None
    by_item = {line.item_code: line for line in cs.lines}
    for row in qtn.items:
        line = by_item.get(row.item_code)
        if line and flt(line.selling_rate):
            row.rate = row.price_list_rate = line.selling_rate
            row.discount_percentage = 0
            if line.delivery:
                row.custom_delivery = line.delivery
    qtn.custom_freight_amount = cs.total_freight_charged
