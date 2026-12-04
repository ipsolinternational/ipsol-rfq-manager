"""Supplier evidence and recommendations from permission-visible ERP records."""
from datetime import timedelta
from collections import defaultdict
import frappe
from frappe.utils import getdate, today
from ipsol_rfq_manager.intelligence_math import number, percentage, supplier_score
from ipsol_rfq_manager.reporting import download


def _documents(doctype, supplier, company, from_date, to_date, child=None):
    if not frappe.has_permission(doctype, "read"):
        return []
    filters = {"docstatus": 1}
    if company: filters["company"] = company
    if not child: filters["supplier"] = supplier
    date_field = "posting_date" if doctype == "Purchase Receipt" else "transaction_date"
    if from_date and to_date: filters[date_field] = ["between", [from_date, to_date]]
    elif from_date: filters[date_field] = [">=", from_date]
    elif to_date: filters[date_field] = ["<=", to_date]
    rows = frappe.get_list(doctype, filters=filters,
                          or_filters=[[child, "supplier", "=", supplier]] if child else None,
                          fields=["name"], distinct=True, limit_page_length=1001)
    if len(rows) > 1000:
        frappe.throw("More than 1,000 " + doctype + " records match. Narrow the date range.")
    docs = []
    for row in rows:
        doc = frappe.get_doc(doctype, row.name)
        doc.check_permission("read")
        docs.append(doc)
    return docs


@frappe.whitelist()
def scorecard(supplier, company=None, from_date=None, to_date=None):
    supplier_doc = frappe.get_doc("Supplier", supplier)
    supplier_doc.check_permission("read")
    if company: frappe.get_doc("Company", company).check_permission("read")
    if from_date and to_date and getdate(from_date) > getdate(to_date):
        frappe.throw("From date must be before To date.")
    rfqs = _documents("Request for Quotation", supplier, company, from_date, to_date, "Request for Quotation Supplier")
    quotes = _documents("Supplier Quotation", supplier, company, from_date, to_date)
    orders = _documents("Purchase Order", supplier, company, from_date, to_date)
    receipts = _documents("Purchase Receipt", supplier, company, from_date, to_date)
    rfq_quotes, reviewed, accepted, quote_by_name = set(), 0, 0, {}
    first_quote_days = {}
    rfq_dates = {d.name: getdate(d.transaction_date) for d in rfqs}
    for doc in quotes:
        quote_by_name[doc.name] = doc
        for row in doc.items:
            ref = row.get("request_for_quotation")
            if ref:
                rfq_quotes.add(ref)
                if ref in rfq_dates:
                    elapsed = max(0, (getdate(doc.transaction_date) - rfq_dates[ref]).days)
                    first_quote_days[ref] = min(elapsed, first_quote_days.get(ref, elapsed))
            status = row.get("ipsol_technical_compliance")
            if not status or status == "Unreviewed": status = doc.get("ipsol_technical_compliance")
            if status in ("Compliant", "Rejected", "Deviation"):
                reviewed += 1
                accepted += status == "Compliant"
    responded, dispatch_failed, dispatched = 0, 0, 0
    for doc in rfqs:
        rows = [r for r in doc.suppliers if r.supplier == supplier]
        responded += bool(doc.name in rfq_quotes or any(r.get("ipsol_response_status") in (
            "Will Quote", "Quotation Received", "Technical Clarification", "No Stock", "No Quote", "Not Our Product", "Discontinued Product") for r in rows))
        dispatch_failed += any(r.get("ipsol_dispatch_state") == "Failed" for r in rows)
        dispatched += any(r.get("ipsol_dispatch_state") == "Queued" or r.get("email_sent") for r in rows)
    won_quotes, order_rows = set(), {}
    for doc in orders:
        for row in doc.items:
            if row.get("supplier_quotation") in quote_by_name:
                won_quotes.add(row.supplier_quotation)
            order_rows[row.name] = row
    on_time, delivered, good_qty, bad_qty = 0, 0, 0.0, 0.0
    receipt_sources = set()
    quality_rates, quality_quantities = [], defaultdict(lambda: {"accepted": 0.0, "rejected": 0.0})
    def quality(uom, accepted_qty, rejected_qty):
        if accepted_qty + rejected_qty > 0:
            quality_rates.append(accepted_qty / (accepted_qty + rejected_qty) * 100)
            quality_quantities[uom or "Unknown UOM"]["accepted"] += accepted_qty
            quality_quantities[uom or "Unknown UOM"]["rejected"] += rejected_qty
    for doc in receipts:
        if doc.get("is_return"):
            continue  # Returns need causal review; do not mix negative quantities.
        for row in doc.items:
            factor = number(row.get("conversion_factor"), 1) or 1
            good_qty += max(0, number(row.get("qty"), 0)) * factor
            bad_qty += max(0, number(row.get("rejected_qty"), 0)) * factor
            quality(row.get("stock_uom"), max(0, number(row.get("qty"), 0)) * factor,
                    max(0, number(row.get("rejected_qty"), 0)) * factor)
            source = order_rows.get(row.get("purchase_order_item"))
            if source and source.get("schedule_date"):
                receipt_sources.add(source.name)
                delivered += 1
                on_time += getdate(doc.posting_date) <= getdate(source.schedule_date)
    # Drop-ship trades may have no Purchase Receipt. Use completed shipment
    # evidence only for PO rows that were not already measured from a receipt.
    shipment_samples = 0
    if frappe.db.exists("DocType", "IPSOL Shipment") and frappe.has_permission("IPSOL Shipment", "read"):
        sf = {"supplier": supplier, "status": "Delivered"}
        if company: sf["company"] = company
        if from_date and to_date: sf["actual_delivery"] = ["between", [from_date, to_date]]
        elif from_date: sf["actual_delivery"] = [">=", from_date]
        elif to_date: sf["actual_delivery"] = ["<=", to_date]
        shipments = frappe.get_list("IPSOL Shipment", filters=sf, pluck="name", limit_page_length=1001)
        if len(shipments) > 1000: frappe.throw("Narrow shipment history by date.")
        for name in shipments:
            shipment = frappe.get_doc("IPSOL Shipment", name)
            if not frappe.has_permission("IPSOL Shipment", "read", doc=shipment): continue
            for row in shipment.items:
                if row.purchase_order_item in receipt_sources: continue
                source = order_rows.get(row.purchase_order_item)
                due = source.get("schedule_date") if source else shipment.expected_delivery
                if due and shipment.actual_delivery:
                    delivered += 1
                    shipment_samples += 1
                    on_time += getdate(shipment.actual_delivery) <= getdate(due)
                good_qty += max(0, number(row.received_qty, 0))
                bad_qty += max(0, number(row.rejected_qty, 0))
                quality(row.stock_uom, max(0, number(row.received_qty, 0)), max(0, number(row.rejected_qty, 0)))
    rating = number(supplier_doc.get("custom_supplier_rating"))
    metrics = {"response_rate": percentage(responded, len(rfqs)), "quotation_rate": percentage(len(rfq_quotes & set(rfq_dates)), len(rfqs)),
               "quotation_success": percentage(len(won_quotes), len(quotes)), "technical_acceptance": percentage(accepted, reviewed),
               "on_time_delivery": percentage(on_time, delivered), "quality_acceptance": round(sum(quality_rates) / len(quality_rates), 2) if quality_rates else None,
               "management_score": rating * 20 if rating is not None and 0 < rating <= 5 else None}
    certificates = certificate_alerts(company=company, supplier=supplier)
    return {"supplier": supplier, "company": company, "verification": supplier_doc.get("ipsol_verification"),
            "disabled": bool(supplier_doc.get("disabled") or supplier_doc.get("prevent_rfqs")), "metrics": metrics,
            "rating": supplier_score(metrics), "samples": {"rfqs": len(rfqs), "responses": responded, "quotes": len(quotes),
            "awarded_quotes": len(won_quotes), "reviewed_lines": reviewed, "receipt_lines_with_due_date": delivered,
            "shipment_lines_with_due_date": shipment_samples, "quality_reviewed_lines": len(quality_rates)},
            "quality_quantities_by_stock_uom": dict(quality_quantities),
            "quality_method": "Average acceptance percentage per receipt/shipment line; unlike stock units are not added together.",
            "email_health": {"queued_or_sent_rfqs": dispatched, "failed_preparations": dispatch_failed,
                             "note": "Queue preparation is not a delivery or inbox-placement confirmation."},
            "average_quote_response_days": round(sum(first_quote_days.values()) / len(first_quote_days), 1) if first_quote_days else None,
            "certificates": certificates, "method": "Free rules using visible ERP records", "requires_review": True}


@frappe.whitelist()
def certificate_alerts(company=None, supplier=None, days=30):
    if not frappe.has_permission("IPSOL Supplier Certificate", "read"):
        return []
    days = number(days)
    if days is None or days < 0 or days > 365:
        frappe.throw("Days must be between 0 and 365.")
    filters = {"expires_on": ["<=", str(getdate(today()) + timedelta(days=int(days)))]}
    if company: filters["company"] = company
    if supplier: filters["supplier"] = supplier
    rows = frappe.get_list("IPSOL Supplier Certificate", filters=filters,
                           fields=["name", "company", "supplier", "certificate_type", "expires_on", "verification_status"],
                           order_by="expires_on asc", limit_page_length=1001)
    if len(rows) > 1000:
        frappe.throw("Narrow certificate filters to 1,000 records.")
    for row in rows:
        row["days_remaining"] = (getdate(row.expires_on) - getdate(today())).days
        row["expired"] = row.days_remaining < 0
    return rows


def validate_certificate(doc, method=None):
    frappe.get_doc("Company", doc.company).check_permission("read")
    frappe.get_doc("Supplier", doc.supplier).check_permission("read")
    if doc.issued_on and getdate(doc.issued_on) > getdate(doc.expires_on):
        frappe.throw("Certificate expiry must not precede its issue date.")
    if doc.get("certificate_file"):
        file_name = frappe.db.get_value("File", {"file_url": doc.certificate_file}, "name")
        if not file_name:
            frappe.throw("Upload the certificate as an ERPNext attachment.")
        frappe.get_doc("File", file_name).check_permission("read")


def validate_capability(doc, method=None):
    frappe.get_doc("Company", doc.company).check_permission("read")
    frappe.get_doc("Supplier", doc.supplier).check_permission("read")
    if not doc.item_code and not doc.item_group:
        frappe.throw("Select an Item or Item Group for the supplier capability.")
    if doc.item_code:
        item = frappe.get_doc("Item", doc.item_code)
        item.check_permission("read")
        if doc.item_group and doc.item_group != item.item_group:
            frappe.throw("The capability Item Group must match the selected Item.")
        doc.item_group = item.item_group
    elif doc.item_group:
        frappe.get_doc("Item Group", doc.item_group).check_permission("read")


@frappe.whitelist()
def recommend(item_codes, company=None):
    items = frappe.parse_json(item_codes) if isinstance(item_codes, str) else item_codes
    if not isinstance(items, list) or not 1 <= len(items) <= 100 or any(not isinstance(i, str) for i in items):
        frappe.throw("Select 1 to 100 items.")
    if company: frappe.get_doc("Company", company).check_permission("read")
    groups, item_groups = set(), {}
    for name in items:
        item = frappe.get_doc("Item", name)
        item.check_permission("read")
        groups.add(item.item_group)
        item_groups[name] = item.item_group
    # Item Group and Supplier Group are different masters. Capability matching
    # therefore requires explicit item group capability rows, never name equality.
    from ipsol_rfq_manager.price_history import search
    histories = search(items, company=company, source_type="Both")
    evidence, capability = {}, {}
    for row in histories:
        evidence.setdefault(row["supplier"], set()).add(row["item_code"])
    if frappe.has_permission("IPSOL Supplier Capability", "read"):
        filters = {"verified": 1}
        if company: filters["company"] = company
        capabilities = frappe.get_list("IPSOL Supplier Capability", filters=filters,
            or_filters=[["item_code", "in", items], ["item_group", "in", sorted(groups)]],
            fields=["supplier", "item_code", "item_group"], limit_page_length=1001)
        if len(capabilities) > 1000: frappe.throw("Narrow capability selection by company.")
        for row in capabilities:
            matches = {row.item_code} & set(items) if row.item_code else {i for i, group in item_groups.items() if group == row.item_group}
            capability.setdefault(row.supplier, set()).update(matches)
    names = sorted(set(evidence) | set(capability))
    if not names: return []
    suppliers = frappe.get_list("Supplier", filters={"name": ["in", names], "disabled": 0, "prevent_rfqs": 0,
                                "ipsol_verification": ["not in", ["Blocked", "Under Review"]]},
                                fields=["name", "supplier_name", "custom_supplier_rating", "ipsol_verification", "ipsol_product_notes"],
                                limit_page_length=1001)
    if len(suppliers) > 1000: frappe.throw("Narrow supplier recommendation by company or fewer items.")
    result = []
    for supplier in suppliers:
        historical = evidence.get(supplier.name, set())
        qualified = capability.get(supplier.name, set())
        matched = historical | qualified
        if not matched:
            continue
        result.append(dict(supplier, covered_items=sorted(matched), coverage_percent=percentage(len(matched), len(set(items))),
                           historical_items=sorted(historical), verified_capability_items=sorted(qualified),
                           evidence="Submitted quotation/purchase or explicitly verified item/group capability", requires_review=True))
    return sorted(result, key=lambda r: (-r["coverage_percent"], -(number(r.get("custom_supplier_rating"), 0)), r["name"]))


@frappe.whitelist()
def export_scorecard(supplier, company=None, from_date=None, to_date=None, format="pdf"):
    data = scorecard(supplier, company, from_date, to_date)
    rows = [{"metric": k.replace("_", " ").title(), "value": "No evidence" if v is None else v}
            for k, v in data["metrics"].items()]
    rows += [{"metric": "Sample: " + k.replace("_", " "), "value": v} for k, v in data["samples"].items()]
    download("Supplier Scorecard", [("metric", "Metric"), ("value", "Value")], rows, format,
             supplier + "; percentages use permission-visible evidence only. Missing evidence does not count as success.")
