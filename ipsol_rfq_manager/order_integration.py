"""Native order mapping with source provenance and quantity reservations.

Drafts reserve quantities as well as submitted orders. A cancelled order releases
its quantity. Row locks prevent two saves from consuming the same remaining stock.
"""
from collections import defaultdict

import frappe
from frappe.utils import flt

from ipsol_rfq_manager.pricing import number, remaining_stock


def _read(dt, name):
    doc = frappe.get_doc(dt, name)
    doc.check_permission("read")
    return doc


def _quantities(value, valid):
    value = frappe.parse_json(value) if value else {}
    if not isinstance(value, dict) or set(value) - set(valid):
        frappe.throw("Quantities must refer to selected source item rows.")
    return value


def _reserved(dt, field, source, excluding=None, extra=None):
    filters = {field: source, "parenttype": dt, "docstatus": ["<", 2], "parent": ["!=", excluding or ""]}
    filters.update(extra or {})
    # These totals enforce integrity across all users. They do not return names or confidential values.
    rows = frappe.get_all(dt + " Item", filters=filters, fields=["qty", "conversion_factor"], limit_page_length=0)
    return sum(flt(r.qty) * flt(r.conversion_factor or 1) for r in rows)


@frappe.whitelist()
def prepare_sales_order(quotation, quantities=None):
    from erpnext.selling.doctype.quotation.quotation import make_sales_order
    quote = _read("Quotation", quotation)
    if quote.docstatus != 1 or not frappe.has_permission("Sales Order", "create"):
        frappe.throw("A submitted quotation and Sales Order creation permission are required.")
    quantities = _quantities(quantities, [i.name for i in quote.items])
    order = make_sales_order(quotation)
    sources = {i.name: i for i in quote.items}
    rows = []
    for item in order.items:
        source = sources[item.quotation_item]
        try:
            qty = float(remaining_stock(source.qty, source.conversion_factor or 1,
                                        _reserved("Sales Order", "quotation_item", source.name), quantities.get(source.name)))
        except ValueError as exc:
            frappe.throw(str(exc))
        if qty > 0:
            item.qty = qty
            item.stock_qty = qty * flt(source.conversion_factor or 1)
            item.ipsol_opportunity_item = source.get("ipsol_opportunity_item")
            rows.append(item)
    if not rows:
        frappe.throw("All quotation quantities are already reserved by active Sales Orders.")
    order.set("items", rows)
    order.ipsol_costing = quote.get("ipsol_costing")
    order.ipsol_opportunity = quote.opportunity
    order.run_method("calculate_taxes_and_totals")
    return order.as_dict()


@frappe.whitelist()
def purchase_sources(sales_order):
    from ipsol_rfq_manager.costing import private_record, verify_snapshot
    order = _read("Sales Order", sales_order)
    if order.docstatus != 1 or not order.get("ipsol_costing"):
        frappe.throw("Choose a submitted Sales Order linked to protected costing.")
    record = private_record(order.ipsol_costing)
    snapshot = verify_snapshot(record)
    quotes = sorted({r["quotation"] for r in snapshot["selected_offers"]})
    return dict(costing=record.name, offers=[dict(name=q, supplier=_read("Supplier Quotation", q).supplier) for q in quotes])


@frappe.whitelist()
def prepare_purchase_order(costing, supplier_quotation, sales_order=None, quantities=None):
    from ipsol_rfq_manager.costing import private_record, verify_snapshot
    from erpnext.buying.doctype.supplier_quotation.supplier_quotation import make_purchase_order
    record = private_record(costing)
    quote = _read("Quotation", record.quotation)
    if quote.docstatus != 1 or not frappe.has_permission("Purchase Order", "create"):
        frappe.throw("Submit the customer quotation and obtain Purchase Order creation permission first.")
    snapshot = verify_snapshot(record)
    selected = {r["item_row"]: r for r in snapshot["selected_offers"] if r["quotation"] == supplier_quotation}
    if not selected:
        frappe.throw("This supplier quotation was not selected in the costing.")
    source = _read("Supplier Quotation", supplier_quotation)
    if source.docstatus != 1 or source.company != quote.company:
        frappe.throw("The selected supplier quotation must be submitted in the same company.")
    if not sales_order:
        orders = frappe.get_list("Sales Order", filters={"ipsol_costing": costing, "docstatus": 1}, pluck="name", limit_page_length=2)
        if len(orders) != 1:
            frappe.throw("Choose the submitted Sales Order for this Purchase Order.")
        sales_order = orders[0]
    so = _read("Sales Order", sales_order)
    if so.docstatus != 1 or so.get("ipsol_costing") != costing or so.company != source.company:
        frappe.throw("The submitted Sales Order must use this costing and company.")
    quantities = _quantities(quantities, [i.name for i in so.items])
    order = make_purchase_order(supplier_quotation, args={"filtered_children": list(selected)})
    templates = {i.supplier_quotation_item: i.as_dict() for i in order.items}
    by_quotation_item = {r["customer_quotation_item"]: r for r in selected.values()}
    order.set("items", [])
    local_reserved = defaultdict(float)
    for sale in so.items:
        selection = by_quotation_item.get(sale.quotation_item)
        if not selection or selection["item_row"] not in templates:
            continue
        source_id = selection["item_row"]
        factor = flt(selection["conversion_factor"])
        source_row = next(i for i in source.items if i.name == source_id)
        remaining_sale = max(0, flt(sale.qty) * flt(sale.conversion_factor) - _reserved("Purchase Order", "sales_order_item", sale.name))
        remaining_source = max(0, flt(source_row.qty) * flt(source_row.conversion_factor) - _reserved("Purchase Order", "supplier_quotation_item", source_id) - local_reserved[source_id])
        remaining_selection = max(0, flt(selection["qty"]) * factor - _selected_reserved(costing, source_id) - local_reserved[source_id])
        qty = min(remaining_sale, remaining_source, remaining_selection) / factor
        if sale.name in quantities:
            try:
                wanted = float(number(quantities[sale.name], "Purchase quantity", "0.000000001"))
            except ValueError as exc:
                frappe.throw(str(exc))
            if wanted - qty > 0.000001:
                frappe.throw("Requested purchase quantity exceeds unreserved Sales Order, supplier offer or selected source quantities.")
            qty = wanted
        if qty <= 0:
            continue
        values = templates[source_id].copy()
        for key in ("name", "parent", "parenttype", "parentfield", "idx", "docstatus", "creation", "modified", "owner", "modified_by"):
            values.pop(key, None)
        values.update(qty=qty, stock_qty=qty * factor, sales_order=so.name, sales_order_item=sale.name)
        order.append("items", values)
        local_reserved[source_id] += qty * factor
    if not order.items:
        frappe.throw("All selected source quantities are already reserved, or the Sales Order has no matching source lines.")
    order.ipsol_costing = costing
    order.ipsol_opportunity = record.opportunity
    order.run_method("calculate_taxes_and_totals")
    return order.as_dict()


def _selected_reserved(costing, source, excluding=None):
    # Parent query is internal to a quantity guard; never expose another user's records.
    names = frappe.get_all("Purchase Order", filters={"ipsol_costing": costing, "docstatus": ["<", 2], "name": ["!=", excluding or ""]}, pluck="name", limit_page_length=0)
    if not names:
        return 0
    return _reserved("Purchase Order", "supplier_quotation_item", source, excluding, {"parent": ["in", names]})


def validate_unique_source(doc, method=None):
    """Always protect app costings; optionally extend reservations to ordinary orders."""
    if doc.docstatus == 2:
        return
    previous = doc.get_doc_before_save()
    if previous and previous.get("ipsol_costing") and previous.ipsol_costing != doc.get("ipsol_costing"):
        frappe.throw("The selected costing reference cannot be removed or changed manually.")
    protected = bool(doc.get("ipsol_costing"))
    if not protected and not int(frappe.conf.get("ipsol_v13_order_guard") or 0):
        return
    sales = doc.doctype == "Sales Order"
    field = "quotation_item" if sales else "supplier_quotation_item"
    dt = "Quotation Item" if sales else "Supplier Quotation Item"
    grouped = defaultdict(list)
    for item in doc.items:
        if item.get(field):
            grouped[item.get(field)].append(item)
        elif protected:
            frappe.throw("Every sourced order item must retain its original source line.")
    # Lock in stable order. All callers use SQ/Quotation rows first, then Sales Order rows.
    for source in sorted(grouped):
        frappe.db.get_value(dt, source, "name", for_update=True)
    for source, items in grouped.items():
        original = frappe.db.get_value(dt, source, ["parent", "item_code", "qty", "uom", "conversion_factor", "stock_uom", "rate", "discount_percentage"], as_dict=True)
        if not original:
            frappe.throw("An order source line no longer exists.")
        parent_dt = "Quotation" if sales else "Supplier Quotation"
        parent = _read(parent_dt, original.parent)
        if parent.docstatus != 1 or parent.company != doc.company:
            frappe.throw("Order sources must be submitted documents in the same company.")
        if sales and parent.quotation_to == "Customer" and parent.party_name != doc.customer:
            frappe.throw("The Sales Order customer differs from the selected quotation.")
        if not sales and parent.supplier != doc.supplier:
            frappe.throw("The Purchase Order supplier differs from the selected offer.")
        if protected and (parent.currency != doc.currency or flt(parent.get("additional_discount_percentage")) != flt(doc.get("additional_discount_percentage"))):
            frappe.throw("Create a revised source quotation before changing a sourced order's currency or document discount.")
        stock = 0
        for item in items:
            if item.item_code != original.item_code or item.get("stock_uom") != original.stock_uom:
                frappe.throw("An order source line must retain its item and stock UOM.")
            if item.uom != original.uom or abs(flt(item.conversion_factor) - flt(original.conversion_factor)) > 0.000001:
                frappe.throw("Retain the source UOM and conversion factor when creating a partial sourced order.")
            if protected and (abs(flt(item.rate) - flt(original.rate)) > 0.000001 or abs(flt(item.discount_percentage) - flt(original.discount_percentage)) > 0.000001):
                frappe.throw("Revise the source quotation before changing a sourced order price or item discount.")
            try:
                stock += float(number(item.qty, "Order quantity", "0.000000001") * number(item.conversion_factor, "UOM factor", "0.000000001"))
            except ValueError as exc:
                frappe.throw(str(exc))
            expected_parent = item.get("prevdoc_docname") if sales else item.get("supplier_quotation")
            if expected_parent != original.parent:
                frappe.throw("An order row does not match its source document.")
        capacity = flt(original.qty) * flt(original.conversion_factor or 1)
        if stock + _reserved(doc.doctype, field, source, doc.name) - capacity > 0.000001:
            frappe.throw("This order would exceed the remaining source quantity, including other saved draft orders. Reduce the quantity or cancel the unused draft.")
    if protected:
        _validate_selected_provenance(doc, grouped)


def _validate_selected_provenance(doc, grouped):
    from ipsol_rfq_manager.costing import verify_snapshot
    record = frappe.get_doc("IPSOL Confidential Costing", doc.ipsol_costing)
    snapshot = verify_snapshot(record)
    if doc.company != record.company:
        frappe.throw("The costing company must match the order company.")
    doc.ipsol_opportunity = record.opportunity
    sales = doc.doctype == "Sales Order"
    selected = {r["customer_quotation_item"] if sales else r["item_row"]: r for r in snapshot["selected_offers"]}
    for source, items in grouped.items():
        if source not in selected:
            frappe.throw("An order item was not selected in the protected costing.")
        chosen = selected[source]
        if sales:
            for item in items:
                if item.prevdoc_docname != record.quotation:
                    frappe.throw("The Sales Order must use the costed customer quotation.")
                item.ipsol_opportunity_item = chosen.get("opportunity_item")
        else:
            stock = sum(flt(i.qty) * flt(i.conversion_factor) for i in items)
            if stock + _selected_reserved(record.name, source, doc.name) - flt(chosen["qty"]) * flt(chosen["conversion_factor"]) > 0.000001:
                frappe.throw("Purchase quantity exceeds the source quantity selected for this costing.")
    if not sales:
        so_groups = defaultdict(list)
        for item in doc.items:
            if not item.get("sales_order") or not item.get("sales_order_item"):
                frappe.throw("Source-linked Purchase Orders require a submitted Sales Order line.")
            so_groups[item.sales_order_item].append(item)
        for name in sorted(so_groups):
            frappe.db.get_value("Sales Order Item", name, "name", for_update=True)
        for name, items in so_groups.items():
            source = frappe.db.get_value("Sales Order Item", name, ["parent", "quotation_item", "item_code", "qty", "conversion_factor", "stock_uom"], as_dict=True)
            if not source:
                frappe.throw("The Sales Order source line no longer exists.")
            order = _read("Sales Order", source.parent)
            if order.docstatus != 1 or order.get("ipsol_costing") != record.name or order.company != doc.company:
                frappe.throw("Purchase source must belong to a submitted Sales Order using this costing.")
            for item in items:
                choice = selected.get(item.supplier_quotation_item)
                if item.sales_order != source.parent or not choice or choice["customer_quotation_item"] != source.quotation_item or item.item_code != source.item_code:
                    frappe.throw("The chosen supplier does not match this Sales Order line's approved source.")
            total = sum(flt(i.qty) * flt(i.conversion_factor) for i in items)
            if total + _reserved("Purchase Order", "sales_order_item", name, doc.name) - flt(source.qty) * flt(source.conversion_factor) > 0.000001:
                frappe.throw("Purchase quantities exceed the remaining Sales Order quantity, including saved drafts.")
