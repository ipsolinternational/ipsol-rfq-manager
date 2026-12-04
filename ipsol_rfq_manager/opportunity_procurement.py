"""Opportunity-centred sourcing, comparable offers and protected customer offers."""
from collections import defaultdict
from html import escape
from statistics import median
import hashlib
import json

import frappe
from frappe.utils import flt, today

from ipsol_rfq_manager.pricing import cost_rows, json_numbers, number


def _read(doctype, name):
    doc = frappe.get_doc(doctype, name)
    doc.check_permission("read")
    return doc


def _json(value, default):
    return frappe.parse_json(value) if value not in (None, "") else default


def _fail(exc):
    frappe.throw(str(exc))


def _rate(source, target, on_date):
    from erpnext.setup.utils import get_exchange_rate
    value = 1 if source == target else get_exchange_rate(source, target, on_date)
    try:
        return float(number(value, f"Exchange rate {source} → {target}", "0.000000001"))
    except ValueError:
        frappe.throw(f"No positive exchange rate is available from {source} to {target} for {on_date}.")


def _opportunity_links(dt):
    return [f.fieldname for f in frappe.get_meta(dt).fields if f.fieldtype == "Link" and f.options == "Opportunity"]


@frappe.whitelist()
def resolve_opportunity(doctype, name):
    if doctype not in ("Opportunity", "Request for Quotation", "Supplier Quotation", "Quotation", "Sales Order", "Purchase Order"):
        frappe.throw("This document does not support procurement navigation.")
    doc = _read(doctype, name)
    if doctype == "Opportunity":
        return doc.name
    linked = {doc.get(f) for f in _opportunity_links(doctype) if doc.get(f)}
    if doctype in ("Sales Order", "Purchase Order"):
        for row in doc.get("items") or []:
            parent = row.get("prevdoc_docname") if doctype == "Sales Order" else row.get("supplier_quotation")
            source_dt = "Quotation" if doctype == "Sales Order" else "Supplier Quotation"
            if parent and frappe.has_permission(source_dt, "read", doc=parent):
                source = _read(source_dt, parent)
                if source.get("opportunity"):
                    linked.add(source.opportunity)
    if len(linked) != 1:
        frappe.throw("Link this document to exactly one Opportunity before opening procurement.")
    name = linked.pop()
    _read("Opportunity", name)
    return name


@frappe.whitelist()
def supplier_offers(opportunity):
    opp = _read("Opportunity", opportunity)
    rfqs = set()
    for field in _opportunity_links("Request for Quotation"):
        rfqs.update(frappe.get_list("Request for Quotation", filters={field: opportunity, "company": opp.company, "docstatus": ["<", 2]}, pluck="name", limit_page_length=0))
    parents = set(frappe.get_all("Supplier Quotation Item", filters={"request_for_quotation": ["in", sorted(rfqs)], "parenttype": "Supplier Quotation"}, pluck="parent", limit_page_length=0)) if rfqs else set()
    if frappe.get_meta("Supplier Quotation").has_field("opportunity"):
        parents.update(frappe.get_list("Supplier Quotation", filters={"opportunity": opportunity, "company": opp.company, "docstatus": ["<", 2]}, pluck="name", limit_page_length=0))
    offers = frappe.get_list("Supplier Quotation", filters={"name": ["in", sorted(parents)], "company": opp.company, "docstatus": ["<", 2]}, fields=["name", "supplier", "company", "currency", "grand_total", "docstatus", "transaction_date"], limit_page_length=0) if parents else []
    # An inaccessible newer revision still invalidates an older visible source; no hidden prices or names are returned.
    superseded = set(frappe.get_all("Supplier Quotation", filters={"ipsol_revises": ["in", [o.name for o in offers]], "company": opp.company, "docstatus": 1}, pluck="ipsol_revises", limit_page_length=0)) if offers else set()
    docs = {}
    for offer in offers:
        doc = docs[offer.name] = _read("Supplier Quotation", offer.name)
        if doc.docstatus == 1 and doc.get("ipsol_revises"):
            superseded.add(doc.ipsol_revises)
    for offer in offers:
        doc = docs[offer.name]
        for field in ("incoterm", "named_place", "valid_till", "payment_terms_template", "ipsol_revises", "ipsol_revision"):
            offer[field] = doc.get(field)
        offer["delivery"] = doc.get("custom_delivery_time") or doc.get("delivery_time")
        offer["superseded"] = offer.name in superseded
        supplier = _read("Supplier", doc.supplier)
        offer["rating"] = supplier.get("custom_supplier_rating")
        offer["supplier_blocked"] = bool(supplier.get("disabled") or supplier.get("prevent_rfqs") or supplier.get("ipsol_verification") == "Blocked")
    return {"opportunity": opportunity, "company": opp.company, "currency": frappe.get_cached_value("Company", opp.company, "default_currency"), "rfqs": sorted(rfqs), "offers": offers}


def _stock_qty(row):
    factor = row.get("conversion_factor")
    if factor is None and row.get("item_code"):
        from erpnext.stock.get_item_details import get_conversion_factor
        factor = get_conversion_factor(row.item_code, row.uom, throw_if_missing=True)["conversion_factor"]
    return flt(row.get("qty")) * flt(factor or 1)


@frappe.whitelist()
def make_request_for_quotation(source_name, target_doc=None):
    """Persist the native mapper's transient Opportunity row identity."""
    from erpnext.crm.doctype.opportunity.opportunity import make_request_for_quotation as native_mapper
    doc = native_mapper(source_name, target_doc)
    doc.opportunity = source_name
    for row in doc.items:
        row.ipsol_opportunity_item = row.get("opportunity_item") or row.get("ipsol_opportunity_item")
    return doc


def demand_map(opp, rfq_docs):
    """Explicit source links win. Auto-match only one unambiguous exact item/UOM line."""
    opportunity_items = {i.name: i for i in opp.items}
    mapping = {}
    for rfq in rfq_docs:
        for row in rfq.items:
            explicit = row.get("ipsol_opportunity_item") or row.get("opportunity_item")
            if explicit:
                if explicit not in opportunity_items:
                    frappe.throw("An RFQ line points outside its Opportunity.")
                source = opportunity_items[explicit]
                if row.item_code != source.item_code:
                    frappe.throw("An RFQ source link must refer to the same Opportunity item.")
                mapping[row.name] = explicit
                continue
            candidates = [i.name for i in opp.items if i.item_code == row.item_code and i.uom == row.uom and abs(flt(i.qty) - flt(row.qty)) < 0.000001]
            if len(candidates) == 1:
                mapping[row.name] = candidates[0]
    return mapping


def validate_rfq_links(doc, method=None):
    opportunities = {doc.get(f) for f in _opportunity_links(doc.doctype) if doc.get(f)}
    if len(opportunities) > 1:
        frappe.throw("All Opportunity links on an RFQ must refer to the same Opportunity.")
    if not opportunities:
        return
    opp = _read("Opportunity", opportunities.pop())
    if doc.company != opp.company:
        frappe.throw("RFQ and Opportunity must belong to the same company.")
    mapping = demand_map(opp, [doc])
    for item in doc.items:
        item.ipsol_opportunity_item = mapping.get(item.name)


@frappe.whitelist()
def map_demand(rfq, mappings):
    doc = _read("Request for Quotation", rfq)
    doc.check_permission("write")
    if doc.docstatus == 2:
        frappe.throw("Cancelled RFQs cannot be mapped.")
    mappings = _json(mappings, {})
    if not isinstance(mappings, dict) or set(mappings) - {i.name for i in doc.items}:
        frappe.throw("Choose existing RFQ lines.")
    for row in doc.items:
        if row.name in mappings:
            row.ipsol_opportunity_item = mappings[row.name]
    validate_rfq_links(doc)
    doc.save()
    doc.add_comment("Info", "Opportunity demand links reviewed and mapped by " + frappe.session.user)
    return doc.as_dict()


@frappe.whitelist()
def demand_options(rfq):
    doc = _read("Request for Quotation", rfq)
    opportunity = resolve_opportunity("Request for Quotation", rfq)
    opp = _read("Opportunity", opportunity)
    return dict(opportunity=opportunity,
                items=[dict(name=i.name, idx=i.idx, item_code=i.item_code, uom=i.uom, qty=i.qty, mapped=i.get("ipsol_opportunity_item")) for i in doc.items],
                demand=[dict(name=i.name, idx=i.idx, item_code=i.item_code, uom=i.uom, qty=i.qty) for i in opp.items])


def validate_supplier_offer(doc, method=None):
    for item in doc.items:
        for field in ("ipsol_minimum_qty", "ipsol_delivery_days", "ipsol_volume_per_unit", "ipsol_duty_pct"):
            try:
                number(item.get(field), field, 0)
            except ValueError as exc:
                _fail(exc)
        if item.get("ipsol_technical_compliance") == "Deviation" and not item.get("ipsol_technical_deviation"):
            frappe.throw("Describe each technical deviation before saving the supplier offer.")
        if item.get("request_for_quotation_item"):
            ref = frappe.db.get_value("Request for Quotation Item", item.request_for_quotation_item,
                                      ["parent", "ipsol_opportunity_item"], as_dict=True)
            if not ref or ref.parent != item.request_for_quotation:
                frappe.throw("Supplier quotation items must reference their actual RFQ lines.")
            if ref.ipsol_opportunity_item:
                item.ipsol_opportunity_item = ref.ipsol_opportunity_item
    if doc.get("ipsol_revises"):
        frappe.db.get_value("Supplier Quotation", doc.ipsol_revises, "name", for_update=True)
        previous = _read("Supplier Quotation", doc.ipsol_revises)
        if previous.docstatus != 1 or previous.supplier != doc.supplier or previous.company != doc.company or previous.name == doc.name:
            frappe.throw("Supplier quote revisions must retain the original supplier and company.")
        if previous.get("opportunity") != doc.get("opportunity"):
            frappe.throw("A supplier quotation revision must retain its Opportunity.")
        doc.ipsol_revision = int(previous.get("ipsol_revision") or 0) + 1
        seen = {doc.name, previous.name}
        ancestor = previous.get("ipsol_revises")
        while ancestor:
            if ancestor in seen or len(seen) > 100:
                frappe.throw("Supplier quotation revision links must not form a cycle.")
            seen.add(ancestor)
            ancestor = frappe.db.get_value("Supplier Quotation", ancestor, "ipsol_revises")


@frappe.whitelist()
def create_supplier_revision(supplier_quotation):
    source = _read("Supplier Quotation", supplier_quotation)
    source.check_permission("write")
    if source.docstatus != 1 or not frappe.has_permission("Supplier Quotation", "create"):
        frappe.throw("A submitted supplier quotation and create permission are required.")
    frappe.db.get_value("Supplier Quotation", source.name, "name", for_update=True)
    existing = frappe.get_list("Supplier Quotation", filters={"ipsol_revises": source.name, "docstatus": 0}, pluck="name", limit_page_length=1)
    if existing:
        return _read("Supplier Quotation", existing[0]).as_dict()
    doc = frappe.copy_doc(source)
    doc.docstatus = 0
    doc.status = "Draft"
    doc.transaction_date = today()
    if doc.get("valid_till") and str(doc.valid_till) < today():
        doc.valid_till = None
    doc.ipsol_revises = source.name
    doc.ipsol_revision = int(source.get("ipsol_revision") or 0) + 1
    doc.insert()
    return doc.as_dict()


@frappe.whitelist()
def compare_items(opportunity, currency=None):
    data = supplier_offers(opportunity)
    opp = _read("Opportunity", opportunity)
    currency = currency or data["currency"]
    _read("Currency", currency)
    rfq_docs = [_read("Request for Quotation", name) for name in data["rfqs"]]
    mapping = demand_map(opp, rfq_docs)
    demand = {i.name: i for i in opp.items}
    rows, rates = [], {}
    for offer in data["offers"]:
        if offer.docstatus != 1:
            continue
        doc = _read("Supplier Quotation", offer.name)
        if doc.currency not in rates:
            try:
                rates[doc.currency] = _rate(doc.currency, currency, today())
            except frappe.ValidationError:
                rates[doc.currency] = None
        quote_value = sum(flt(i.get("net_amount") or i.amount) for i in doc.items)
        for item in doc.items:
            if item.get("request_for_quotation") and item.request_for_quotation not in data["rfqs"]:
                continue
            demand_id = item.get("ipsol_opportunity_item") or mapping.get(item.get("request_for_quotation_item"))
            if not demand_id and not item.get("request_for_quotation"):
                matching = [i.name for i in opp.items if i.item_code == item.item_code and i.uom == item.uom and flt(i.qty) == flt(item.qty)]
                demand_id = matching[0] if len(matching) == 1 else None
            if demand_id and demand_id not in demand:
                continue
            requested = demand.get(demand_id)
            factor = flt(item.get("conversion_factor") or 1)
            rate = flt(item.net_rate if item.get("net_rate") is not None else item.rate)
            exchange = rates[doc.currency]
            extra_rate = rate * flt(doc.get("ipsol_comparison_cost")) / quote_value if quote_value > 0 else 0
            technical = item.get("ipsol_technical_compliance")
            if not technical or technical == "Unreviewed":
                technical = doc.get("ipsol_technical_compliance") or "Unreviewed"
            r = dict(quotation=doc.name, supplier=doc.supplier, company=doc.company, currency=doc.currency,
                     comparison_currency=currency, item_row=item.name, item_code=item.item_code,
                     description=item.description, uom=item.uom, stock_uom=item.get("stock_uom") or item.uom,
                     qty=flt(item.qty), rate=rate, rfq=item.get("request_for_quotation"),
                     rfq_item=item.get("request_for_quotation_item"), opportunity_item=demand_id,
                     demand_key=demand_id or item.get("request_for_quotation_item") or item.name,
                     requested_stock_qty=_stock_qty(requested) if requested else None,
                     conversion_factor=factor, rating=flt(offer.get("rating")), incoterm=doc.get("incoterm"),
                     named_place=doc.get("named_place"), payment_terms=doc.get("payment_terms_template"),
                     comparison_incoterm=doc.get("ipsol_normalized_incoterm") or doc.get("incoterm"),
                     comparison_place=doc.get("ipsol_normalized_place") or doc.get("named_place"),
                     delivery=offer.get("delivery"), delivery_days=item.get("ipsol_delivery_days"),
                     valid_till=doc.get("valid_till"), technical_compliance=technical,
                     technical_deviation=item.get("ipsol_technical_deviation"), brand=item.get("brand"),
                     manufacturer=item.get("ipsol_manufacturer"), origin=item.get("ipsol_origin"),
                     alternative_for=item.get("ipsol_alternative_for"), minimum_qty=flt(item.get("ipsol_minimum_qty")),
                     weight_per_unit=flt(item.get("weight_per_unit")), volume_per_unit=flt(item.get("ipsol_volume_per_unit")),
                     duty_pct=flt(item.get("ipsol_duty_pct")), hs_code=item.get("ipsol_hs_code"),
                     source_extra_rate=extra_rate,
                     normalized_rate=(rate + extra_rate) * exchange / factor if exchange and factor > 0 else None,
                     exchange_rate=exchange, expired=bool(doc.get("valid_till") and str(doc.valid_till) < today()),
                     superseded=offer.get("superseded"), supplier_blocked=offer.get("supplier_blocked"),
                     lowest_comparable=False, recommended=False, deviation_pct=None)
            r["selection_reason"] = ("Superseded revision" if r["superseded"] else "Supplier is blocked" if r["supplier_blocked"] else
                                     "Expired offer" if r["expired"] else "Technical review required" if technical != "Compliant" else
                                     "Map Opportunity line" if not demand_id else "Missing positive price or quantity" if rate <= 0 or r["qty"] <= 0 or factor <= 0 else
                                     "Mark the alternative item explicitly" if requested and item.item_code != requested.item_code and item.get("ipsol_alternative_for") != requested.item_code else
                                     "Missing exchange rate" if not exchange else "")
            r["selectable"] = not bool(r["selection_reason"])
            r["partial_offer"] = bool(requested and _stock_qty(item) + 0.000001 < _stock_qty(requested))
            rows.append(r)
    groups = defaultdict(list)
    for r in rows:
        # Shared destination + Incoterm + payment terms are required for like-for-like selection.
        if r["selectable"] and r["comparison_incoterm"] and r["comparison_place"]:
            key = (r["company"], r["demand_key"], r["stock_uom"], r["comparison_incoterm"], r["comparison_place"].strip().casefold(), r["payment_terms"])
            groups[key].append(r)
    for group in groups.values():
        values = [r["normalized_rate"] for r in group]
        mid, low = median(values), min(values)
        for r in group:
            r["lowest_comparable"] = r["normalized_rate"] == low
            r["deviation_pct"] = round((r["normalized_rate"] / mid - 1) * 100, 2)
            r["high_deviation"] = abs(r["deviation_pct"]) >= 30
        rated = [r for r in group if 0 < r["rating"] <= 5]
        if rated:
            best = sorted(rated, key=lambda r: (- (0.8 * low / r["normalized_rate"] + 0.2 * r["rating"] / 5), r["delivery_days"] or 99999, r["item_row"]))[0]
            best["recommended"] = True
    return rows


def _selected(opportunity, selections, currency, quantities=None):
    selected = _json(selections, [])
    quantities = _json(quantities, {})
    if not isinstance(selected, list) or not selected or any(not isinstance(k, str) for k in selected) or len(selected) != len(set(selected)):
        frappe.throw("Select unique supplier quotation items.")
    if not isinstance(quantities, dict) or set(quantities) - set(selected):
        frappe.throw("Quantities must belong to selected offer items.")
    available = {r["item_row"]: r for r in compare_items(opportunity, currency)}
    rows, stock = [], defaultdict(float)
    for key in selected:
        if key not in available or not available[key]["selectable"]:
            frappe.throw("Select current, technically compliant, unexpired and mapped supplier offer items.")
        row = available[key].copy()
        try:
            qty = float(number(quantities.get(key, min(row["qty"], row["requested_stock_qty"] / row["conversion_factor"])), "Selected quantity", "0.000000001", row["qty"]))
        except ValueError as exc:
            _fail(exc)
        if qty < row["minimum_qty"]:
            frappe.throw("Selected quantity is below the supplier's minimum order quantity.")
        row["qty"] = qty
        row["converted_rate"] = row["rate"] * row["exchange_rate"]
        row["source_landed_expense"] = row["source_extra_rate"] * row["exchange_rate"] * qty
        row["original_rate"] = row["rate"]
        stock[row["demand_key"]] += qty * row["conversion_factor"]
        if stock[row["demand_key"]] - row["requested_stock_qty"] > 0.000001:
            frappe.throw("Selected supplier quantities exceed the Opportunity demand. Reduce quantities or deselect a duplicate offer.")
        rows.append(row)
    return rows


def _calculation(opportunity, selections, markup, currency, expenses=0, overrides=None, expense_breakdown=None,
                 profit_method="markup", quantities=None, allocation_basis="value", expense_lines=None,
                 discount_pct=0, risk_pct=0, commission_pct=0):
    rows = _selected(opportunity, selections, currency, quantities)
    allowed = {"freight", "insurance", "customs_duty", "additional_customs_duty", "regulatory_duty", "nonrecoverable_tax", "recoverable_tax", "clearing", "port", "transport", "banking", "other"}
    breakdown = _json(expense_breakdown, {})
    overrides = _json(overrides, {})
    lines = _json(expense_lines, [])
    if not isinstance(breakdown, dict) or set(breakdown) - allowed or not isinstance(lines, list) or len(lines) > 500:
        frappe.throw("Invalid expense breakdown.")
    if not isinstance(overrides, dict) or set(overrides) - {r["item_row"] for r in rows}:
        frappe.throw("Profit overrides must refer to selected item rows.")
    lines = [dict(category=k, amount=v, recoverable=k == "recoverable_tax") for k, v in breakdown.items()] + list(lines)
    if flt(expenses):
        lines.append(dict(category="other", amount=expenses))
    for line in lines:
        if not isinstance(line, dict) or line.get("category") not in allowed or set(line) - {"category", "supplier", "amount", "recoverable"}:
            frappe.throw("Each expense needs a supported category, amount and optional selected supplier.")
        line["recoverable"] = line.get("category") == "recoverable_tax"
    try:
        result = json_numbers(cost_rows(rows, lines, allocation_basis, profit_method, markup, overrides, discount_pct, risk_pct, commission_pct))
    except ValueError as exc:
        _fail(exc)
    result["expense_lines"] = lines
    result["currency"] = currency
    result["date"] = today()
    result["default_markup"] = flt(markup)
    result["item_overrides"] = overrides
    result["selected_offers"] = result.pop("rows")
    return result


def request_fingerprint(**values):
    """Bind an idempotency key to its exact business input, excluding the key itself."""
    payload = {}
    for key, value in values.items():
        if key in ("selections", "overrides", "expense_breakdown", "quantities", "expense_lines"):
            payload[key] = _json(value, [] if key in ("selections", "expense_lines") else {})
        else:
            payload[key] = value
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


@frappe.whitelist()
def preview_costing(opportunity, selections, markup, currency, expenses=0, overrides=None, expense_breakdown=None,
                    profit_method="markup", quantities=None, allocation_basis="value", expense_lines=None,
                    discount_pct=0, risk_pct=0, commission_pct=0):
    if not frappe.has_permission("IPSOL Confidential Costing", "create"):
        frappe.throw("Assign IPSOL Costing User or IPSOL Costing Manager to prepare protected costings.", frappe.PermissionError)
    return _calculation(opportunity, selections, markup, currency, expenses, overrides, expense_breakdown,
                        profit_method, quantities, allocation_basis, expense_lines, discount_pct, risk_pct, commission_pct)


@frappe.whitelist()
def create_customer_quotation(opportunity, selections, markup, currency, expenses=0, overrides=None, expense_breakdown=None,
                              profit_method="markup", quantities=None, allocation_basis="value", expense_lines=None,
                              discount_pct=0, risk_pct=0, commission_pct=0, revision_of=None, request_key=None):
    from ipsol_rfq_manager.costing import sign_snapshot
    opp = _read("Opportunity", opportunity)
    opp.check_permission("write")
    if not frappe.has_permission("Quotation", "create") or not frappe.has_permission("IPSOL Confidential Costing", "create"):
        frappe.throw("Quotation and confidential costing creation permissions are required.", frappe.PermissionError)
    fingerprint = request_fingerprint(opportunity=opportunity, selections=selections, markup=markup, currency=currency,
                                      expenses=expenses, overrides=overrides, expense_breakdown=expense_breakdown,
                                      profit_method=profit_method, quantities=quantities, allocation_basis=allocation_basis,
                                      expense_lines=expense_lines, discount_pct=discount_pct, risk_pct=risk_pct,
                                      commission_pct=commission_pct, revision_of=revision_of)
    frappe.db.get_value("Opportunity", opportunity, "name", for_update=True)
    if request_key:
        if not isinstance(request_key, str) or len(request_key) > 100:
            frappe.throw("Invalid creation request key.")
        existing = frappe.get_list("IPSOL Confidential Costing", filters={"request_key": request_key, "opportunity": opportunity}, fields=["name", "quotation"], limit_page_length=1)
        if existing:
            from ipsol_rfq_manager.costing import private_record, verify_snapshot
            prior = verify_snapshot(private_record(existing[0].name))
            if prior.get("request_fingerprint") != fingerprint:
                frappe.throw("This request key was already used with different selections or prices. Open the existing quotation or begin a new costing revision.")
            return _read("Quotation", existing[0].quotation).as_dict()
    result = _calculation(opportunity, selections, markup, currency, expenses, overrides, expense_breakdown,
                          profit_method, quantities, allocation_basis, expense_lines, discount_pct, risk_pct, commission_pct)
    # Hold source documents through insertion so cancellation/revision cannot race a new customer offer.
    for source_name in sorted({r["quotation"] for r in result["selected_offers"]}):
        frappe.db.get_value("Supplier Quotation", source_name, "name", for_update=True)
    result = _calculation(opportunity, selections, markup, currency, expenses, overrides, expense_breakdown,
                          profit_method, quantities, allocation_basis, expense_lines, discount_pct, risk_pct, commission_pct)
    rows = result["selected_offers"]
    revision = None
    if revision_of:
        from ipsol_rfq_manager.costing import private_record
        revision = private_record(revision_of)
        if revision.opportunity != opportunity or revision.company != opp.company:
            frappe.throw("A costing revision must belong to the same Opportunity and company.")
    from erpnext.crm.doctype.opportunity.opportunity import make_quotation
    doc = make_quotation(opportunity)
    if revision:
        doc.ipsol_revision_of = revision.quotation
        doc.ipsol_revision_reason = "Costing revision"
    doc.set("items", [])
    doc.opportunity = opportunity
    doc.currency = currency
    doc.conversion_rate = _rate(currency, frappe.get_cached_value("Company", opp.company, "default_currency"), today())
    doc.ignore_pricing_rule = 1
    doc.additional_discount_percentage = flt(discount_pct)
    doc.discount_amount = 0
    doc.apply_discount_on = "Net Total"
    doc.set("pricing_rules", [])
    for row in rows:
        doc.append("items", dict(item_code=row["item_code"], description=row["description"], qty=row["qty"],
                                  uom=row["uom"], stock_uom=row["stock_uom"], conversion_factor=row["conversion_factor"],
                                  rate=row["selling_rate"], price_list_rate=row["selling_rate"],
                                  discount_percentage=0, discount_amount=0, margin_type="", margin_rate_or_amount=0,
                                  ipsol_opportunity_item=row["opportunity_item"], prevdoc_docname=opportunity, prevdoc_doctype="Opportunity"))
    # Native insertion runs ERPNext validations/taxes. Explicit prices are checked after validation.
    doc.insert()
    for row, item in zip(rows, doc.items):
        expected = flt(row["selling_rate"], item.precision("rate"))
        if abs(flt(item.rate) - expected) > 0.000001:
            frappe.throw("ERPNext changed a sourced selling rate. Review pricing rules before generating the quotation.")
        row["customer_quotation_item"] = item.name
        # Only the final selling price goes to the customer document.
        row["selling_rate"] = item.rate
    result["company"] = opp.company
    result["request_fingerprint"] = fingerprint
    result["company_conversion_rate"] = doc.conversion_rate
    result["exchange_rates"] = {r["currency"]: r["exchange_rate"] for r in rows}
    minimum = flt(frappe.get_cached_value("Company", opp.company, "ipsol_minimum_margin"))
    costing = frappe.new_doc("IPSOL Confidential Costing")
    costing.update(dict(opportunity=opportunity, company=opp.company, quotation=doc.name, currency=currency,
                        revision_of=revision_of, revision=int(revision.revision or 1) + 1 if revision else 1,
                        request_key=request_key, approval_status="Pending" if result["totals"]["margin_pct"] + 0.000001 < minimum else "Not Required",
                        costing_snapshot=frappe.as_json(result)))
    costing.snapshot_digest = sign_snapshot(costing)
    costing.insert()
    doc.db_set("ipsol_costing", costing.name, update_modified=False)
    doc.ipsol_costing = costing.name
    return doc.as_dict()


def _export(title, columns, rows, format):
    if format not in ("xlsx", "pdf"):
        frappe.throw("Choose XLSX or PDF.")
    data = [columns] + [[r.get(k) for k in columns] for r in rows]
    if format == "pdf":
        from frappe.utils.pdf import get_pdf
        html = "<h2>" + escape(title) + "</h2><p>Internal procurement review</p><table style='width:100%;font-size:8px;border-collapse:collapse' border='1'>" + "".join("<tr>" + "".join("<td>" + escape(str(v if v is not None else "")) + "</td>" for v in line) + "</tr>" for line in data) + "</table>"
        output = get_pdf(html, {"orientation": "Landscape"})
    else:
        from frappe.utils.xlsxutils import make_xlsx
        # Quote text beginning with spreadsheet formula characters.
        safe = [["'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v for v in line] for line in data]
        output = make_xlsx(safe, title[:31]).getvalue()
    frappe.response.update(filename=title + "." + format, filecontent=output, type="binary")


@frappe.whitelist()
def export_comparison(opportunity, format="xlsx", currency=None):
    columns = ["quotation", "supplier", "rfq", "opportunity_item", "item_code", "qty", "uom", "currency", "rate", "comparison_currency", "normalized_rate", "stock_uom", "incoterm", "named_place", "delivery", "delivery_days", "rating", "technical_compliance", "technical_deviation", "brand", "manufacturer", "origin", "minimum_qty", "valid_till", "deviation_pct", "lowest_comparable", "recommended", "selection_reason"]
    _export("Supplier Comparison", columns, compare_items(opportunity, currency), format)


@frappe.whitelist()
def export_offers(opportunity, format="xlsx"):
    columns = ["name", "supplier", "company", "transaction_date", "currency", "grand_total", "incoterm", "named_place", "delivery", "rating", "valid_till", "payment_terms_template", "docstatus", "superseded"]
    offers = supplier_offers(opportunity)["offers"]
    for row in offers:
        if row.docstatus == 0:
            row["grand_total"] = "Price entry pending"
    _export("Supplier Offers", columns, offers, format)
