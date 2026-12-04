import frappe

@frappe.whitelist()
def supplier_offers(opportunity):
    opp = frappe.get_doc("Opportunity", opportunity)
    opp.check_permission("read")
    meta = frappe.get_meta("Request for Quotation")
    fields = [f.fieldname for f in meta.fields if f.fieldtype == "Link" and f.options == "Opportunity"]
    if not fields:
        frappe.throw("Configure an Opportunity link on Request for Quotation first.")
    rfqs = set()
    for field in fields:
        rfqs.update(frappe.get_list("Request for Quotation", filters={field: opportunity, "docstatus": ["<", 2]}, pluck="name", limit_page_length=0))
    if not rfqs:
        return {"rfqs": [], "offers": []}
    parents = frappe.get_all("Supplier Quotation Item", filters={"request_for_quotation": ["in", sorted(rfqs)], "parenttype": "Supplier Quotation"}, pluck="parent")
    offers = frappe.get_list("Supplier Quotation", filters={"name": ["in", sorted(set(parents))], "docstatus": ["<", 2]}, fields=["name", "supplier", "company", "currency", "grand_total", "docstatus", "transaction_date"], limit_page_length=0) if parents else []
    return {"rfqs": sorted(rfqs), "offers": offers}


@frappe.whitelist()
def compare_items(opportunity):
    data = supplier_offers(opportunity)
    rows = []
    for offer in data["offers"]:
        if offer.docstatus != 1:
            continue
        doc = frappe.get_doc("Supplier Quotation", offer.name)
        doc.check_permission("read")
        for item in doc.items:
            if item.request_for_quotation not in data["rfqs"]:
                continue
            rows.append({"quotation": doc.name, "supplier": doc.supplier,
                         "company": doc.company, "currency": doc.currency,
                         "item_row": item.name, "item_code": item.item_code,
                         "description": item.description, "uom": item.uom,
                         "qty": item.qty, "rate": item.rate,
                         "rfq": item.request_for_quotation,
                         "rfq_item": item.get("request_for_quotation_item"),
                         "conversion_factor": item.get("conversion_factor") or 1})
    lowest = {}
    for r in rows:
        if not r["rfq_item"] or r["rate"] <= 0:
            continue
        key = (r["company"], r["rfq"], r["rfq_item"], r["currency"], r["uom"], r["qty"], r["conversion_factor"])
        lowest[key] = min(lowest.get(key, r["rate"]), r["rate"])
    for r in rows:
        key = (r["company"], r["rfq"], r["rfq_item"], r["currency"], r["uom"], r["qty"], r["conversion_factor"])
        r["lowest_comparable"] = key in lowest and r["rate"] == lowest[key]
    return rows

@frappe.whitelist()
def create_customer_quotation(opportunity, selections, markup, currency, expenses=0, overrides=None, expense_breakdown=None):
    from frappe.utils import flt
    opp = frappe.get_doc("Opportunity", opportunity)
    opp.check_permission("read")
    if not frappe.has_permission("Quotation", "create"):
        frappe.throw("Quotation creation permission required.")
    markup = flt(markup)
    if not 0 <= markup <= 100:
        frappe.throw("Markup must be between 0 and 100 percent.")
    selected = frappe.parse_json(selections)
    if not isinstance(selected, list) or not selected or len(selected) != len(set(selected)):
        frappe.throw("Select unique supplier quotation items.")
    available = {r["item_row"]: r for r in compare_items(opportunity)}
    if any(key not in available for key in selected):
        frappe.throw("Select submitted offers belonging to this Opportunity.")
    rows = [available[key] for key in selected]
    if any(r["company"] != opp.company or r["rate"] <= 0 for r in rows):
        frappe.throw("Offers must have positive prices and match the Opportunity company.")
    frappe.get_doc("Currency", currency).check_permission("read")
    from erpnext.setup.utils import get_exchange_rate
    from frappe.utils import today
    rates = {}
    for r in rows:
        source = r["currency"]
        if source not in rates:
            rates[source] = 1.0 if source == currency else flt(get_exchange_rate(source, currency, today()))
        if rates[source] <= 0:
            frappe.throw("Missing exchange rate from " + source + " to " + currency)
        r["original_rate"] = r["rate"]
        r["exchange_rate"] = rates[source]
        r["rate"] *= rates[source]
    expense_breakdown = frappe.parse_json(expense_breakdown) if expense_breakdown else {}
    allowed = {"freight", "insurance", "customs_duty", "additional_customs_duty", "regulatory_duty", "nonrecoverable_tax", "clearing", "port", "transport", "banking", "other"}
    if not isinstance(expense_breakdown, dict) or any(k not in allowed or flt(v) < 0 for k,v in expense_breakdown.items()):
        frappe.throw("Invalid expense breakdown.")
    expenses = flt(expenses) + sum(flt(v) for v in expense_breakdown.values())
    if expenses < 0:
        frappe.throw("Expenses cannot be negative.")
    overrides = frappe.parse_json(overrides) if overrides else {}
    if not isinstance(overrides, dict) or any(k not in selected or not 0 <= flt(v) <= 100 for k, v in overrides.items()):
        frappe.throw("Invalid item markup overrides.")
    if any(r["qty"] <= 0 or not r["rfq_item"] for r in rows):
        frappe.throw("Selected offers require positive quantities and original RFQ item references.")
    keys = [(r["rfq"], r["rfq_item"]) for r in rows]
    if len(keys) != len(set(keys)):
        frappe.throw("Select only one offer per RFQ item.")
    total = sum(r["qty"] * r["rate"] for r in rows)
    from erpnext.crm.doctype.opportunity.opportunity import make_quotation
    doc = make_quotation(opportunity)
    doc.set("items", [])
    for r in rows:
        doc.append("items", {"item_code": r["item_code"], "description": r["description"],
                             "qty": r["qty"], "uom": r["uom"], "rate": r["rate"] * (1 + expenses / total) * (1 + flt(overrides.get(r["item_row"], markup)) / 100)})
    doc.currency = currency
    base_currency = frappe.get_cached_value("Company", opp.company, "default_currency")
    doc.conversion_rate = 1 if currency == base_currency else flt(get_exchange_rate(currency, base_currency, today()))
    if doc.conversion_rate <= 0:
        frappe.throw("Missing quotation to company currency exchange rate.")
    doc.ignore_pricing_rule = 1
    # Save both records in the same request transaction; never submit automatically.
    costing = frappe.new_doc("IPSOL Confidential Costing")
    costing.check_permission("create")
    doc.insert()
    costing.opportunity = opportunity
    costing.quotation = doc.name
    costing.currency = currency
    costing.costing_snapshot = frappe.as_json({
        "date": today(), "company": opp.company, "exchange_rates": rates,
        "company_conversion_rate": doc.conversion_rate,
        "expense_breakdown": expense_breakdown, "total_expenses": expenses,
        "default_markup": markup, "item_overrides": overrides,
        "selected_offers": rows, "converted_purchase_total": total,
        "selling_items": [{"item_code": i.item_code, "qty": i.qty, "rate": i.rate} for i in doc.items]
    })
    costing.insert()
    return doc.as_dict()


@frappe.whitelist()
def export_comparison(opportunity):
    from frappe.utils.xlsxutils import make_xlsx
    rows = compare_items(opportunity)
    columns = ["quotation", "supplier", "rfq", "item_code", "qty", "uom", "currency", "rate", "lowest_comparable"]
    data = [columns] + [[r.get(k) for k in columns] for r in rows]
    output = make_xlsx(data, "Supplier Comparison")
    frappe.response["filename"] = "Supplier Comparison.xlsx"
    frappe.response["filecontent"] = output.getvalue()
    frappe.response["type"] = "binary"
