"""Partial-shipment planning and execution evidence; no stock/ledger posting."""
import frappe
from frappe.utils import getdate, today

from ipsol_rfq_manager.operations_common import (
    check_company, check_user, company_query, opportunity_for, readable,
)
from ipsol_rfq_manager.operations_domain import delay_costs, number, validate_quantities

STAGES = ("Planned", "Manufacturing", "Ready for Inspection", "Inspection Passed", "Ready to Ship",
          "Booked", "In Transit", "Customs Clearance", "Delivered", "Cancelled")


def permission_query_conditions(user=None):
    conditions = [company_query(user=user)]
    for field, dt in (("sales_order", "Sales Order"), ("purchase_order", "Purchase Order")):
        names = frappe.get_list(dt, pluck="name", limit_page_length=0, user=user) if frappe.has_permission(dt, "read", user=user) else []
        allowed = ",".join(frappe.db.escape(n) for n in names)
        conditions.append("(coalesce(%s,'')='' or %s in (%s))" % (field, field, allowed) if allowed else "coalesce(%s,'')=''" % field)
    return " and ".join("(" + c + ")" for c in conditions)


def has_permission(doc, user=None, ptype=None):
    if not doc.get("company"):
        return ptype == "create"
    if not frappe.has_permission("Company", "read", doc=doc.company, user=user):
        return False
    for field, dt in (("sales_order", "Sales Order"), ("purchase_order", "Purchase Order")):
        if doc.get(field) and not frappe.has_permission(dt, "read", doc=doc.get(field), user=user):
            return False
    return True


def _orders(doc):
    orders = {}
    for key, dt in (("sales_order", "Sales Order"), ("purchase_order", "Purchase Order")):
        if doc.get(key):
            order = readable(dt, doc.get(key))
            if order.company != doc.company or (order.docstatus != 1 and doc.status != "Cancelled"):
                frappe.throw("Shipment orders must be submitted and belong to the selected company.")
            orders[key] = order
    if not orders:
        frappe.throw("Link a submitted Sales Order or Purchase Order.")
    return orders


def _reserved(field, source_row, exclude=None):
    rows = frappe.get_all("IPSOL Shipment Item", filters={field: source_row}, fields=["parent", "qty"])
    parents = {r.parent for r in rows if r.parent != exclude}
    if not parents:
        return 0
    active = set(frappe.get_all("IPSOL Shipment", filters={"name": ["in", sorted(parents)],
                               "status": ["!=", "Cancelled"]}, pluck="name"))
    return sum(float(r.qty or 0) for r in rows if r.parent in active and r.parent != exclude)


def validate(doc, method=None):
    check_company(doc.company)
    orders = _orders(doc)
    if doc.status not in STAGES:
        frappe.throw("Invalid shipment stage.")
    if doc.assigned_to:
        check_user(doc.assigned_to, doc.company)
    if not doc.items:
        frappe.throw("Add at least one shipment item.")
    so, po = orders.get("sales_order"), orders.get("purchase_order")
    doc.customer, doc.supplier = (so.customer if so else None), (po.supplier if po else None)
    opportunity = {opportunity_for(o) for o in orders.values()} - {None, ""}
    if len(opportunity) > 1:
        frappe.throw("Linked orders belong to different opportunities.")
    doc.opportunity = next(iter(opportunity), None)
    before = doc.get_doc_before_save()
    if before and before.status == "Cancelled" and doc.status != "Cancelled":
        frappe.throw("Create a new shipment instead of reopening a cancelled shipment.")
    if before and before.status == "Delivered":
        immutable = ("sales_order", "purchase_order", "actual_delivery", "company", "status")
        if any(str(doc.get(k) or "") != str(before.get(k) or "") for k in immutable):
            frappe.throw("A delivered shipment's orders, dates and stage are immutable. Record returns in ERPNext.")
        old_items = [(r.get("purchase_order_item"), r.get("sales_order_item"), r.qty, r.received_qty, r.rejected_qty) for r in before.items]
        new_items = [(r.get("purchase_order_item"), r.get("sales_order_item"), r.qty, r.received_qty, r.rejected_qty) for r in doc.items]
        if old_items != new_items:
            frappe.throw("Delivered quantities are immutable. Use ERPNext receipt/delivery returns for adjustments.")
    keys = sorted({(dt, r.get(field)) for r in doc.items
                   for field, dt in (("purchase_order_item", "Purchase Order Item"), ("sales_order_item", "Sales Order Item"))
                   if r.get(field)})
    for dt, name in keys:
        if not frappe.db.get_value(dt, name, "name", for_update=True):
            frappe.throw("An order item no longer exists.")
    seen = set()
    for row in doc.items:
        if not row.purchase_order_item and not row.sales_order_item:
            frappe.throw("Every shipment row must link an order item.")
        for field, order_key in (("purchase_order_item", "purchase_order"), ("sales_order_item", "sales_order")):
            source_name = row.get(field)
            order = orders.get(order_key)
            if not source_name:
                if order:
                    frappe.throw("Each row must identify its item in every linked order.")
                continue
            if not order:
                frappe.throw("Select the order for this linked row.")
            source = next((r for r in order.items if r.name == source_name), None)
            if not source or source.item_code != row.item_code or source.stock_uom != row.stock_uom:
                frappe.throw("Shipment item and stock UOM must match the linked order item.")
            if (field, source_name) in seen:
                frappe.throw("An order item cannot appear twice in one shipment.")
            seen.add((field, source_name))
            available = float(source.stock_qty or 0) - _reserved(field, source_name, doc.name)
            try:
                validate_quantities(row.qty, row.received_qty, row.rejected_qty,
                                    max(0, available) if doc.status != "Cancelled" else None)
            except ValueError as exc:
                frappe.throw("Row %s: %s" % (row.idx, str(exc)))
        if so and po:
            po_row = next(r for r in po.items if r.name == row.purchase_order_item)
            if po_row.get("sales_order") != so.name or po_row.get("sales_order_item") != row.sales_order_item:
                frappe.throw("The purchase row must be explicitly linked to the selected sales order item.")
        if doc.status == "Delivered" and abs(float(row.qty) - float(row.received_qty or 0) - float(row.rejected_qty or 0)) > 0.000001:
            frappe.throw("Record the accepted and rejected quantity for every delivered row.")
    if doc.inspection_status == "Waived" and not (doc.inspection_notes or "").strip():
        frappe.throw("Record the reason for waiving inspection.")
    if doc.status in ("Inspection Passed", "Ready to Ship", "Booked", "In Transit", "Customs Clearance", "Delivered"):
        if doc.inspection_status not in ("Passed", "Waived"):
            frappe.throw("Pass inspection or record an authorized waiver before release for shipment.")
    if doc.inspection_status == "Passed" and not doc.inspection_date:
        frappe.throw("Record the inspection date.")
    if doc.status in ("In Transit", "Customs Clearance", "Delivered") and not doc.actual_departure:
        frappe.throw("Record the actual departure date.")
    if doc.status == "Delivered" and not doc.actual_delivery:
        frappe.throw("Record the actual delivery date.")
    for earlier, later in (("actual_departure", "arrival_date"), ("arrival_date", "clearance_date"),
                           ("actual_departure", "actual_delivery"), ("etd", "eta")):
        if doc.get(earlier) and doc.get(later) and getdate(doc.get(earlier)) > getdate(doc.get(later)):
            frappe.throw("%s cannot be before %s." % (later.replace("_", " ").title(), earlier.replace("_", " ")))
    if doc.tracking_url and not doc.tracking_url.startswith(("https://", "http://")):
        frappe.throw("Carrier tracking URL must begin with https:// or http://.")
    try:
        number(doc.actual_logistics_cost, "Actual logistics cost")
        costs = delay_costs(doc.expected_delivery, doc.actual_delivery, doc.storage_free_until,
                           doc.clearance_date or doc.actual_delivery, doc.penalty_per_day,
                           doc.demurrage_per_day, doc.penalty_cap, today())
    except ValueError as exc:
        frappe.throw(str(exc))
    doc.demurrage_estimate = costs["demurrage_estimate"]
    doc.penalty_estimate = costs["penalty_estimate"]
    for attachment in doc.documents or []:
        if not attachment.attachment:
            frappe.throw("Attach the document for every shipping document row.")
        # Link only a File visible to the current user; no unrestricted URL copies.
        files = frappe.get_list("File", filters={"file_url": attachment.attachment}, pluck="name", limit_page_length=1)
        if not files:
            frappe.throw("You cannot access one of the shipment attachments.")


@frappe.whitelist()
def plan_shipment(doctype, name):
    if doctype not in ("Sales Order", "Purchase Order"):
        frappe.throw("Plan shipments from a submitted order.")
    source = readable(doctype, name)
    if source.docstatus != 1:
        frappe.throw("Submit the order before planning its shipment.")
    key = "sales_order" if doctype == "Sales Order" else "purchase_order"
    item_key = key + "_item"
    doc = frappe.get_doc(dict(doctype="IPSOL Shipment", company=source.company,
        currency=source.currency, status="Planned", inspection_status="Pending",
        **{key: source.name}, expected_delivery=source.get("delivery_date") or source.get("schedule_date")))
    # Lock before computing the available balances. The same locks are used in
    # validate, including concurrent manual shipment creation.
    for row in sorted(source.items, key=lambda r: r.name):
        frappe.db.get_value(doctype + " Item", row.name, "name", for_update=True)
    for row in source.items:
        remaining = float(row.stock_qty or 0) - _reserved(item_key, row.name)
        if remaining > 0.000001:
            doc.append("items", {item_key: row.name, "item_code": row.item_code, "stock_uom": row.stock_uom,
                                 "description": row.description, "qty": remaining})
    if not doc.items:
        frappe.throw("All order quantities are already allocated to active shipments.")
    doc.insert()
    return doc.as_dict()


@frappe.whitelist()
def overview(company=None, status=None, opportunity=None):
    filters = {}
    if company:
        check_company(company)
        filters["company"] = company
    if status:
        if status not in STAGES:
            frappe.throw("Invalid shipment stage.")
        filters["status"] = status
    if opportunity:
        readable("Opportunity", opportunity)
        filters["opportunity"] = opportunity
    rows = frappe.get_list("IPSOL Shipment", filters=filters,
        fields=["name", "company", "opportunity", "sales_order", "purchase_order", "supplier", "customer", "status",
                "expected_delivery", "actual_delivery", "eta", "inspection_status", "currency",
                "demurrage_estimate", "penalty_estimate", "assigned_to"],
        order_by="modified desc", limit_page_length=500)
    return dict(rows=rows, total=len(rows), truncated=len(rows) == 500,
                overdue=sum(1 for r in rows if r.status not in ("Delivered", "Cancelled")
                            and r.expected_delivery and getdate(r.expected_delivery) < getdate(today())))


@frappe.whitelist()
def shipment_metrics(shipment):
    doc = readable("IPSOL Shipment", shipment)
    costs = delay_costs(doc.expected_delivery, doc.actual_delivery, doc.storage_free_until,
                       doc.clearance_date or doc.actual_delivery, doc.penalty_per_day,
                       doc.demurrage_per_day, doc.penalty_cap, today())
    costs.update(accepted=sum(float(r.received_qty or 0) for r in doc.items),
                 rejected=sum(float(r.rejected_qty or 0) for r in doc.items),
                 shipped=sum(float(r.qty or 0) for r in doc.items))
    return costs


@frappe.whitelist()
def export_report(company=None, status=None, opportunity=None, format="xlsx"):
    from ipsol_rfq_manager.reporting import download
    data = overview(company, status, opportunity)
    if data["truncated"]:
        frappe.throw("Narrow the shipment filters to fewer than 500 rows before exporting.")
    columns = [("name", "Shipment"), ("company", "Company"), ("sales_order", "Sales Order"),
               ("purchase_order", "Purchase Order"), ("supplier", "Supplier"), ("customer", "Customer"),
               ("status", "Stage"), ("inspection_status", "Inspection"), ("expected_delivery", "Delivery Deadline"),
               ("actual_delivery", "Delivered"), ("eta", "ETA"), ("currency", "Currency"),
               ("demurrage_estimate", "Estimated Demurrage"), ("penalty_estimate", "Estimated Penalty")]
    return download("Shipment Execution", columns, data["rows"], format,
                    note="Operational tracking only. Post stock movements and actual charges in the normal ERPNext documents.")
