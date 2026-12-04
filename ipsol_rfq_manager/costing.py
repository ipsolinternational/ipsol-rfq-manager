"""Private costing integrity, approval and estimated-versus-actual reporting."""
import hashlib
import hmac
import json

import frappe
from frappe.utils import now_datetime, today

from ipsol_rfq_manager.pricing import number, target_price


def fingerprint(doc):
    values = dict(company=doc.company, currency=doc.currency,
                  conversion_rate=doc.get("conversion_rate"), discount=doc.get("discount_amount"),
                  additional_discount_percentage=doc.get("additional_discount_percentage"),
                  apply_discount_on=doc.get("apply_discount_on"),
                  items=[dict(name=i.name, code=i.item_code, qty=i.qty, uom=i.uom,
                              factor=i.get("conversion_factor"), rate=i.rate,
                              net_rate=i.get("net_rate"), net_amount=i.get("net_amount")) for i in doc.items])
    return hashlib.sha256(json.dumps(values, sort_keys=True, default=str).encode()).hexdigest()


def sign_snapshot(record):
    key = frappe.conf.get("encryption_key")
    if not key:
        frappe.throw("Configure the site's encryption_key before generating protected costing snapshots.")
    payload = "|".join(str(record.get(k) or "") for k in ("opportunity", "company", "quotation", "currency", "costing_snapshot"))
    return hmac.new(str(key).encode(), payload.encode(), hashlib.sha256).hexdigest()


def verify_snapshot(record):
    if not record.get("snapshot_digest") or not hmac.compare_digest(record.snapshot_digest, sign_snapshot(record)):
        frappe.throw("This costing has no valid integrity signature. Generate a new costing revision from the Opportunity.")
    return frappe.parse_json(record.costing_snapshot)


def private_record(name, permission="read"):
    record = frappe.get_doc("IPSOL Confidential Costing", name)
    record.check_permission(permission)
    frappe.get_doc("Company", record.company).check_permission("read")
    frappe.get_doc("Opportunity", record.opportunity).check_permission("read")
    return record


def validate_costing(doc, method=None):
    verify_snapshot(doc)
    frappe.get_doc("Company", doc.company).check_permission("read")
    if doc.is_new():
        if doc.approval_status not in ("Not Required", "Pending"):
            frappe.throw("A new costing cannot be pre-approved.")
        if doc.get("actual_costs_complete"):
            frappe.throw("A new costing cannot have a completed actual cost review.")
        return
    previous = doc.get_doc_before_save() or frappe.get_doc(doc.doctype, doc.name)
    approval_fields = {"approval_status", "approved_by", "approved_at", "approval_reason", "quotation_fingerprint"}
    actual_fields = {"actual_costs_complete", "actual_reviewed_by", "actual_reviewed_at", "actual_review_note"}
    mutable = approval_fields | actual_fields
    for field in doc.meta.fields:
        if field.fieldname in mutable or field.fieldtype in ("HTML", "Section Break", "Column Break", "Tab Break"):
            continue
        if doc.get(field.fieldname) != previous.get(field.fieldname):
            frappe.throw("Costing snapshots are immutable. Generate a new revision to change costs or source selections.")
    if any(doc.get(k) != previous.get(k) for k in approval_fields):
        _require_approver()
        if doc.approval_status not in ("Approved", "Rejected") or not (doc.approval_reason or "").strip():
            frappe.throw("Record an approval or rejection reason.")
        quote = frappe.get_doc("Quotation", doc.quotation)
        quote.check_permission("read")
        doc.approved_by = frappe.session.user
        doc.approved_at = now_datetime()
        doc.quotation_fingerprint = fingerprint(quote)
    if any(doc.get(k) != previous.get(k) for k in actual_fields):
        _require_approver()
        if not (doc.actual_review_note or "").strip():
            frappe.throw("Record why the actual cost entries are complete or reopened.")
        doc.actual_reviewed_by = frappe.session.user
        doc.actual_reviewed_at = now_datetime()
        if doc.actual_costs_complete and (not _booked_revenue(doc)["all_sales_invoiced"] or not frappe.db.exists("IPSOL Actual Cost", {"costing": doc.name, "category": "Purchase"})):
            frappe.throw("Complete actual cost review requires invoiced or closed Sales Orders and recorded purchase costs.")


def _require_approver():
    if not set(frappe.get_roles()).intersection({"System Manager", "IPSOL Costing Manager"}):
        frappe.throw("IPSOL Costing Manager approval is required.", frappe.PermissionError)


@frappe.whitelist()
def approve(costing, decision, reason):
    _require_approver()
    if decision not in ("Approved", "Rejected"):
        frappe.throw("Choose Approved or Rejected.")
    record = private_record(costing, "write")
    verify_snapshot(record)
    quote = frappe.get_doc("Quotation", record.quotation)
    if quote.docstatus != 0:
        frappe.throw("Only draft quotations can be approved.")
    record.approval_status = decision
    record.approval_reason = reason
    record.save()
    return {"status": record.approval_status, "approved_by": record.approved_by}


def _costed_quote(doc):
    original = frappe.db.get_value("Quotation", doc.name, "ipsol_costing") if not doc.is_new() else None
    if original and doc.get("ipsol_costing") != original:
        frappe.throw("The protected costing reference cannot be removed or replaced manually.")
    if not doc.get("ipsol_costing"):
        return None, None
    # Internal validation must enforce policy even for sales users who cannot read private costs.
    record = frappe.get_doc("IPSOL Confidential Costing", doc.ipsol_costing)
    snapshot = verify_snapshot(record)
    if record.quotation != doc.name or record.company != doc.company or record.opportunity != doc.opportunity:
        frappe.throw("The quotation does not match its protected costing source.")
    if record.currency != doc.currency:
        frappe.throw("Create a new costing revision before changing quotation currency.")
    return record, snapshot


def validate_quotation(doc, method=None):
    record, snapshot = _costed_quote(doc)
    if not record:
        return
    sources = {r["customer_quotation_item"]: r for r in snapshot["selected_offers"]}
    if {i.name for i in doc.items} != set(sources):
        frappe.throw("Create a new costing revision to add or remove source-linked quotation items.")
    for item in doc.items:
        source = sources[item.name]
        if item.item_code != source["item_code"] or item.uom != source["uom"] or abs(float(item.qty) - float(source["qty"])) > 0.000001:
            frappe.throw("Create a new costing revision to change a sourced item, UOM or quantity.")
        if float(item.get("conversion_factor") or 1) != float(source.get("conversion_factor") or 1):
            frappe.throw("A sourced quotation UOM conversion factor cannot change.")
    if doc.get_doc_before_save() and doc.get_doc_before_save().get("ipsol_costing") != doc.ipsol_costing:
        frappe.throw("The protected costing reference cannot be replaced manually.")


def validate_quotation_submission(doc, method=None):
    record, snapshot = _costed_quote(doc)
    if not record:
        return
    validate_quotation(doc)
    for name in sorted({r["quotation"] for r in snapshot["selected_offers"]}):
        frappe.db.get_value("Supplier Quotation", name, "name", for_update=True)
        source = frappe.get_doc("Supplier Quotation", name)
        if source.docstatus != 1 or source.company != doc.company or (source.get("valid_till") and str(source.valid_till) < today()):
            frappe.throw("A selected supplier offer was cancelled or has expired. Create a current costing revision before submitting.")
        if frappe.db.exists("Supplier Quotation", {"ipsol_revises": name, "docstatus": 1}):
            frappe.throw("A newer supplier quotation revision exists. Re-cost the customer offer before submitting.")
        supplier = frappe.get_doc("Supplier", source.supplier)
        if supplier.get("disabled") or supplier.get("prevent_rfqs") or supplier.get("ipsol_verification") == "Blocked":
            frappe.throw("A selected supplier is blocked. Choose an approved source before submitting.")
    landed = sum(float(r["landed_amount"]) for r in snapshot["selected_offers"])
    revenue = sum(float(i.get("net_amount") or 0) for i in doc.items)
    commission_pct = float(snapshot.get("commission_pct") or 0)
    margin = (revenue * (1 - commission_pct / 100) - landed) / revenue * 100 if revenue > 0 else -100
    minimum = float(frappe.get_cached_value("Company", doc.company, "ipsol_minimum_margin") or 0)
    needs_approval = margin + 0.000001 < minimum or revenue <= 0
    if record.approval_status == "Rejected":
        frappe.throw("The current costing approval was rejected.")
    if needs_approval and (record.approval_status != "Approved" or record.quotation_fingerprint != fingerprint(doc)):
        frappe.throw("Current selling prices / discounts are below the company minimum margin. Obtain a fresh costing manager approval.")


@frappe.whitelist()
def reverse_target(target, percentage, profit_method="margin", commission_pct=0):
    if not frappe.has_permission("IPSOL Confidential Costing", "read"):
        frappe.throw("Confidential costing read permission is required.", frappe.PermissionError)
    try:
        return target_price(target, percentage, profit_method, commission_pct)
    except ValueError as exc:
        frappe.throw(str(exc))


def validate_actual_cost(doc, method=None):
    previous = doc.get_doc_before_save()
    if previous and previous.costing != doc.costing:
        frappe.throw("Actual cost records cannot be moved between costings.")
    frappe.db.get_value("IPSOL Confidential Costing", doc.costing, "name", for_update=True)
    record = private_record(doc.costing)
    verify_snapshot(record)
    if doc.company != record.company:
        frappe.throw("Actual costs must belong to the costing company.")
    try:
        number(doc.amount, "Actual cost", 0)
        rate = number(doc.conversion_rate, "Conversion rate", "0.000000001")
    except ValueError as exc:
        frappe.throw(str(exc))
    if doc.currency == record.currency and rate != 1:
        frappe.throw("The conversion rate must be 1 when currencies match.")
    if record.get("actual_costs_complete"):
        frappe.throw("Reopen the actual cost review before changing final cost entries.")
    from ipsol_rfq_manager.opportunity_procurement import _rate
    company_currency = frappe.get_cached_value("Company", record.company, "default_currency")
    doc.base_conversion_rate = _rate(doc.currency, company_currency, str(doc.posting_date))
    if bool(doc.reference_doctype) != bool(doc.reference_name):
        frappe.throw("Choose both evidence document type and name.")
    if doc.reference_doctype:
        if doc.reference_doctype not in ("Purchase Invoice", "Purchase Receipt", "Purchase Order", "Landed Cost Voucher", "Journal Entry", "Payment Entry"):
            frappe.throw("Use a purchasing or accounting evidence document.")
        reference = frappe.get_doc(doc.reference_doctype, doc.reference_name)
        reference.check_permission("read")
        if reference.get("company") != record.company:
            frappe.throw("Cost evidence must belong to the same company.")


def prevent_actual_cost_delete(doc, method=None):
    frappe.db.get_value("IPSOL Confidential Costing", doc.costing, "name", for_update=True)
    record = private_record(doc.costing)
    if record.get("actual_costs_complete"):
        frappe.throw("Reopen the actual cost review before removing cost entries.")


@frappe.whitelist()
def actual_profitability(costing):
    record = private_record(costing)
    snapshot = verify_snapshot(record)
    entries = frappe.get_list("IPSOL Actual Cost", filters={"costing": costing},
                              fields=["name", "category", "amount", "currency", "conversion_rate", "base_conversion_rate", "recoverable", "reference_doctype", "reference_name"], limit_page_length=0)
    total = sum(float(r.amount) * float(r.conversion_rate) for r in entries if not r.recoverable)
    recovery = sum(float(r.amount) * float(r.conversion_rate) for r in entries if r.recoverable)
    quote = frappe.get_doc("Quotation", record.quotation)
    quote.check_permission("read")
    revenue = sum(float(i.get("net_amount") or 0) for i in quote.items)
    estimate = sum(float(r["landed_amount"]) for r in snapshot["selected_offers"])
    actual = _booked_revenue(record)
    actual["company_currency"] = frappe.get_cached_value("Company", record.company, "default_currency")
    actual["recorded_cost_company_currency"] = sum(float(r.amount) * float(r.base_conversion_rate or 0) for r in entries if not r.recoverable)
    actual["booked_profit_company_currency"] = actual["booked_revenue_company_currency"] - actual["recorded_cost_company_currency"]
    actual["actual_costs_complete"] = bool(record.get("actual_costs_complete"))
    actual["final_management_profit"] = (actual["booked_profit_company_currency"] if record.get("actual_costs_complete") and actual["all_sales_invoiced"] and entries and all(r.base_conversion_rate for r in entries) else None)
    return dict(costing=record.name, currency=record.currency, estimated_cost=estimate,
                recorded_actual_cost=total, recoverable_tax=recovery, quoted_revenue=revenue,
                estimated_profit=revenue - estimate, recorded_cost_variance=total - estimate,
                profit_against_recorded_cost=revenue - total, actual_cost_entries=entries,
                actual=actual,
                basis="Estimates use quoted revenue. Booked results use submitted Sales Invoice lines and returns at recorded company-currency amounts; actual costs are explicitly recorded evidence. A final management result requires all sales invoiced and a manager's complete-cost review.")


def _booked_revenue(record):
    all_names = set(frappe.get_all("Sales Order", filters={"ipsol_costing": record.name, "docstatus": ["<", 2]}, pluck="name", limit_page_length=0))
    visible = frappe.get_list("Sales Order", filters={"name": ["in", sorted(all_names)]}, fields=["name", "docstatus", "per_billed", "status"], limit_page_length=0) if all_names else []
    if {r.name for r in visible} != all_names:
        frappe.throw("Read access to every linked Sales Order is required for a complete profitability report.", frappe.PermissionError)
    orders = [r.name for r in visible if r.docstatus == 1]
    lines = set(frappe.get_all("Sales Order Item", filters={"parent": ["in", orders], "parenttype": "Sales Order"}, pluck="name", limit_page_length=0)) if orders else set()
    parents = set(frappe.get_all("Sales Invoice Item", filters={"so_detail": ["in", sorted(lines)], "docstatus": 1}, pluck="parent", limit_page_length=0)) if lines else set()
    invoices = frappe.get_list("Sales Invoice", filters={"name": ["in", sorted(parents)], "docstatus": 1, "company": record.company}, fields=["name"], limit_page_length=0) if parents else []
    if {r.name for r in invoices} != parents:
        frappe.throw("Read access to every linked Sales Invoice is required for a complete profitability report.", frappe.PermissionError)
    revenue = 0
    for invoice in invoices:
        doc = frappe.get_doc("Sales Invoice", invoice.name)
        doc.check_permission("read")
        revenue += sum(float(i.base_net_amount or 0) for i in doc.items if i.get("so_detail") in lines)
    fully_invoiced = bool(orders) and all(r.docstatus == 1 and (float(r.per_billed or 0) >= 99.999 or r.status == "Closed") for r in visible)
    return dict(booked_revenue_company_currency=revenue, all_sales_invoiced=fully_invoiced,
                sales_orders=orders, sales_invoices=sorted(parents))


@frappe.whitelist()
def review_actual_costs(costing, complete, reason):
    _require_approver()
    record = private_record(costing, "write")
    frappe.db.get_value("IPSOL Confidential Costing", record.name, "name", for_update=True)
    verify_snapshot(record)
    complete = int(complete)
    if complete not in (0, 1):
        frappe.throw("Choose complete or reopen.")
    if complete:
        if not _booked_revenue(record)["all_sales_invoiced"]:
            frappe.throw("Invoice or close every linked Sales Order before confirming final cost completeness.")
        if not frappe.db.exists("IPSOL Actual Cost", {"costing": record.name, "category": "Purchase"}):
            frappe.throw("Record the actual purchase costs, plus all applicable expenses, before completion.")
    record.actual_costs_complete = complete
    record.actual_review_note = reason
    record.save()
    return {"complete": bool(record.actual_costs_complete)}
