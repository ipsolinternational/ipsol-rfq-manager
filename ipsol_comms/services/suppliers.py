"""Supplier product-group classification and high-volume lookup."""

import frappe
from frappe.utils import validate_email_address

from ipsol_comms.services.common import safe_scope


RESPONSE_STATUSES = (
    "Awaiting Reply", "Will Quote", "Quotation Received", "Technical Clarification",
    "No Stock", "No Quote", "Not Our Product", "Invalid Email",
    "Discontinued Product", "Do Not Contact",
)


def validate_supplier(doc, method=None):
    groups = [doc.get("supplier_group")] + [r.supplier_group for r in doc.get("custom_ipsol_additional_groups") or []]
    groups = [v for v in groups if v]
    if len(groups) > 11:
        frappe.throw("Maximum one primary plus ten additional Supplier Groups.")
    if len(groups) != len(set(groups)):
        frappe.throw("Primary and additional supplier groups must not contain duplicates.")
    for value in groups:
        if not frappe.db.exists("Supplier Group", value):
            frappe.throw("Invalid Supplier Group: " + value)


@frappe.whitelist()
def fetch_suppliers(rfq, groups, countries=None, business_type=None, verification=None):
    doc = safe_scope("Request for Quotation", rfq, "write")
    groups = frappe.parse_json(groups)
    countries = frappe.parse_json(countries or "[]")
    if (not isinstance(groups, list) or not 1 <= len(groups) <= 11 or
            any(not isinstance(g, str) or not g.strip() for g in groups) or
            len(groups) != len(set(groups))):
        frappe.throw("Select up to 11 unique Supplier Groups (primary plus 10 additional).")
    if (not isinstance(countries, list) or len(countries) > 10 or
            any(not isinstance(c, str) or not c.strip() for c in countries) or
            len(countries) != len(set(countries))):
        frappe.throw("Choose up to 10 unique countries.")
    for group in groups:
        if not frappe.db.exists("Supplier Group", group):
            frappe.throw("Invalid Supplier Group: " + group)
    for country in countries:
        if not frappe.db.exists("Country", country):
            frappe.throw("Invalid Country: " + country)
    filters = {"disabled": 0, "prevent_rfqs": 0}
    if countries:
        filters["country"] = ["in", countries]
    if business_type:
        filters["custom_ipsol_business_classification"] = business_type
    if verification:
        filters["custom_ipsol_verification"] = verification
    # Index-backed two-phase search, not 500 individual Supplier lookups.
    primary = frappe.get_list("Supplier", filters={**filters, "supplier_group": ["in", groups]},
                              pluck="name", limit_page_length=0)
    child = frappe.get_all("IPSOL Supplier Group Row",
                           filters={"supplier_group": ["in", groups], "parenttype": "Supplier"},
                           pluck="parent", limit_page_length=0)
    names = list(set(primary) | set(child))
    if not names:
        return []
    suppliers = frappe.get_list("Supplier", filters={**filters, "name": ["in", names]},
                                fields=["name", "supplier_name", "country", "supplier_group", "email_id",
                                        "supplier_primary_contact", "custom_ipsol_verification",
                                        "custom_ipsol_email_health", "custom_ipsol_do_not_contact"],
                                order_by="name asc", limit_page_length=0)
    result = []
    for supplier in suppliers:
        if supplier.get("custom_ipsol_do_not_contact") or supplier.get("custom_ipsol_verification") == "Blocked" or supplier.get("custom_ipsol_email_health") == "Permanent Reject":
            continue
        email = (supplier.email_id or "").strip().lower()
        valid = bool(email and validate_email_address(email, throw=False))
        result.append({
            "supplier": supplier.name, "supplier_name": supplier.supplier_name,
            "email_id": email, "country": supplier.country, "supplier_group": supplier.supplier_group,
            "verification": supplier.custom_ipsol_verification, "email_health": supplier.custom_ipsol_email_health,
            "send_email": int(valid), "contact": supplier.supplier_primary_contact,
        })
    return result


@frappe.whitelist(methods=["POST"])
def set_classification(rfq, supplier, groups, verification=None, business_type=None, notes=None, reason=None):
    rfq_doc = safe_scope("Request for Quotation", rfq, "write")
    if supplier not in [r.supplier for r in rfq_doc.suppliers]:
        frappe.throw("Supplier is not on this RFQ.")
    doc = frappe.get_doc("Supplier", supplier)
    doc.check_permission("write")
    values = frappe.parse_json(groups)
    if not isinstance(values, list) or not 1 <= len(values) <= 11 or len(values) != len(set(values)):
        frappe.throw("Select one primary Supplier Group and up to 10 unique additional groups.")
    if not (reason or "").strip():
        frappe.throw("Explain why this supplier classification is changing.")
    before = [doc.supplier_group] + [r.supplier_group for r in doc.get("custom_ipsol_additional_groups") or []]
    doc.supplier_group = values[0]
    doc.set("custom_ipsol_additional_groups", [{"supplier_group": group} for group in values[1:]])
    if verification is not None:
        doc.custom_ipsol_verification = verification
    if business_type is not None:
        doc.custom_ipsol_business_classification = business_type
    if notes is not None:
        doc.custom_ipsol_capability_notes = notes
    doc.save()
    doc.add_comment("Comment", "Supplier classifications updated from " + rfq + ": " + (reason or "") +
                    ". Before: " + ", ".join(before) + ". After: " + ", ".join(values))
    return {"groups": values}


@frappe.whitelist(methods=["POST"])
def set_response(rfq, supplier, status, communication=None, create_quotation=0):
    """Mark a supplier's response. 'Quotation Received' only marks the supplier;
    the drafts are made together with Create Supplier Quotations (or here with
    create_quotation=1)."""
    rfq_doc = safe_scope("Request for Quotation", rfq, "write")
    row = next((r for r in rfq_doc.suppliers if r.supplier == supplier), None)
    if row is None:
        frappe.throw("Supplier is not on this RFQ.")
    if status not in RESPONSE_STATUSES or rfq_doc.docstatus != 1:
        frappe.throw("RFQ must be submitted and response status valid.")
    quotation_name = None
    if status == "Quotation Received" and frappe.utils.cint(create_quotation):
        quotation_name = _draft_quotation(rfq_doc, row, supplier)
        _attach_supplier_files(rfq, supplier, quotation_name, communication)
    frappe.db.set_value(row.doctype, row.name, "custom_ipsol_response_status", status)
    if status == "Do Not Contact":
        master = frappe.get_doc("Supplier", supplier)
        master.check_permission("write")
        master.custom_ipsol_do_not_contact = 1
        master.save()
    rfq_doc.add_comment("Comment", f"Supplier {supplier}: {status}")
    return {"status": status, "supplier_quotation": quotation_name}


def _draft_quotation(rfq_doc, row, supplier):
    """The supplier's draft Supplier Quotation for this RFQ (made once, with
    every RFQ item for that supplier at rate 0)."""
    rfq = rfq_doc.name
    # Row lock guarantees repeated clicks cannot create concurrent duplicate drafts.
    frappe.db.sql("SELECT name FROM `tabRequest for Quotation Supplier` WHERE name=%s FOR UPDATE", row.name)
    from erpnext.buying.doctype.request_for_quotation.request_for_quotation import make_supplier_quotation_from_rfq
    candidate = frappe.db.sql("""
        SELECT DISTINCT sq.name FROM `tabSupplier Quotation` sq
        JOIN `tabSupplier Quotation Item` i ON i.parent=sq.name
        WHERE i.request_for_quotation=%s AND sq.supplier=%s AND sq.company=%s
          AND sq.docstatus<2 ORDER BY sq.creation DESC LIMIT 1
    """, (rfq, supplier, rfq_doc.company), as_dict=True)
    if candidate:
        return candidate[0].name
    offer = make_supplier_quotation_from_rfq(rfq, for_supplier=supplier)
    offer.check_permission("create")
    offer.ignore_pricing_rule = 1
    for item in offer.items:
        item.rate = 0
        item.price_list_rate = 0
    offer.insert()
    return offer.name


def _attach_supplier_files(rfq, supplier, quotation, communication=None):
    """Copy the supplier's quotation files (PDF, Excel, Word, drawings…) from
    their emails on this RFQ onto the Supplier Quotation; email logos skipped."""
    from ipsol_comms.services.conversations import attach_offer
    if communication:
        comms = [communication]
    else:
        links = frappe.get_all("IPSOL Conversation Link", filters={
            "scope_doctype": "Request for Quotation", "scope_name": rfq,
            "supplier": supplier, "state": "Included"}, pluck="communication", limit_page_length=0)
        comms = frappe.get_all("Communication", filters={"name": ["in", links], "sent_or_received": "Received",
                                                        "has_attachment": 1},
                               order_by="communication_date desc", pluck="name", limit_page_length=20) if links else []
    copied = 0
    for name in comms:
        try:
            copied += attach_offer(rfq, supplier, quotation, name).get("linked", 0)
        except Exception:
            frappe.log_error(title=f"Attach supplier files to {quotation} failed")
    return copied


@frappe.whitelist(methods=["POST"])
def create_quotations(rfq, suppliers=None):
    """One click: a draft Supplier Quotation for every supplier marked
    'Quotation Received' (or the suppliers given), each with that supplier's
    files attached. Existing drafts are reused, never duplicated."""
    rfq_doc = safe_scope("Request for Quotation", rfq, "write")
    if rfq_doc.docstatus != 1:
        frappe.throw("Submit the RFQ first.")
    from ipsol_comms.services.landed_cost import move_rfq_to_nikeon, wrong_side
    if wrong_side(rfq_doc):
        # a NIKEON RFQ on an IPSOL case: move it to the NIKEON inquiry first
        move_rfq_to_nikeon(rfq)
        rfq_doc = safe_scope("Request for Quotation", rfq, "write")
    wanted = set(frappe.parse_json(suppliers) or []) if suppliers else None
    results = []
    for row in rfq_doc.suppliers:
        status = row.get("custom_ipsol_response_status")
        if wanted is not None:
            if row.supplier not in wanted:
                continue
        elif status != "Quotation Received":
            continue
        try:
            existed = bool(frappe.db.sql("""SELECT 1 FROM `tabSupplier Quotation` sq
                JOIN `tabSupplier Quotation Item` i ON i.parent=sq.name
                WHERE i.request_for_quotation=%s AND sq.supplier=%s AND sq.docstatus<2 LIMIT 1""",
                (rfq, row.supplier)))
            name = _draft_quotation(rfq_doc, row, row.supplier)
            files = _attach_supplier_files(rfq, row.supplier, name)
            if status != "Quotation Received":
                frappe.db.set_value(row.doctype, row.name, "custom_ipsol_response_status", "Quotation Received")
            frappe.db.commit()
            results.append({"supplier": row.supplier, "supplier_quotation": name, "files": files,
                            "existed": existed})
        except Exception as exc:
            frappe.db.rollback()
            frappe.log_error(title=f"Create Supplier Quotation for {row.supplier} failed")
            results.append({"supplier": row.supplier, "error": str(exc)[:200]})
    if results:
        rfq_doc.add_comment("Comment", "Supplier Quotations created: " + ", ".join(
            f"{r['supplier']} ({r.get('supplier_quotation') or 'failed'})" for r in results))
    return results


@frappe.whitelist()
def supplier_classification(rfq, supplier):
    r = safe_scope("Request for Quotation", rfq)
    if supplier not in [row.supplier for row in r.suppliers]:
        frappe.throw("Supplier is not on RFQ")
    doc = frappe.get_doc("Supplier", supplier)
    doc.check_permission("read")
    return {
        "groups": [doc.supplier_group] + [row.supplier_group for row in doc.get("custom_ipsol_additional_groups") or []],
        "verification": doc.get("custom_ipsol_verification"),
        "business_type": doc.get("custom_ipsol_business_classification"),
        "notes": doc.get("custom_ipsol_capability_notes"),
    }
