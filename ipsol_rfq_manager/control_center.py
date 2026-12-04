"""One Opportunity workspace for the full procurement-to-delivery lifecycle."""
import frappe
from frappe.utils import flt


def _linked(doctype, opportunity):
    if not frappe.db.exists("DocType", doctype) or not frappe.has_permission(doctype, "read"):
        return []
    meta = frappe.get_meta(doctype)
    field = "opportunity" if meta.has_field("opportunity") else "ipsol_opportunity" if meta.has_field("ipsol_opportunity") else None
    if not field: return []
    fields = ["name", "docstatus", "modified"] + [f for f in ("status", "company", "currency", "grand_total", "supplier", "customer") if meta.has_field(f)]
    rows = frappe.get_list(doctype, filters={field: opportunity, "docstatus": ["<", 2]}, fields=fields,
                           order_by="modified desc", limit_page_length=1001)
    if len(rows) > 1000: frappe.throw("More than 1,000 linked " + doctype + " records. Use the filtered document list.")
    return rows


def _quotation_actions(quotation):
    from frappe.model.workflow import get_workflow_name, get_transitions, get_workflow, has_approval_access
    doc = frappe.get_doc("Quotation", quotation)
    doc.check_permission("read")
    if get_workflow_name("Quotation"):
        workflow = get_workflow("Quotation")
        # Show the next authorized action, including intermediate approvals.
        return [{"action": t.action, "label": t.action} for t in get_transitions(doc, workflow)
                if has_approval_access(frappe.session.user, doc, t)]
    if doc.docstatus == 0 and frappe.has_permission("Quotation", "submit", doc=doc):
        return [{"action": "Submit", "label": "Submit"}]
    return []


@frappe.whitelist()
def overview(opportunity):
    opp = frappe.get_doc("Opportunity", opportunity)
    opp.check_permission("read")
    procurement = frappe.has_permission("Request for Quotation", "read") and frappe.has_permission("Supplier Quotation", "read")
    if procurement:
        from ipsol_rfq_manager.opportunity_procurement import supplier_offers, compare_items
        data = supplier_offers(opportunity)
        rows = compare_items(opportunity)
    else:
        data, rows = {"rfqs": [], "offers": []}, []
    coverage = []
    for item in opp.get("items") or []:
        offered = [r for r in rows if r.get("opportunity_item") == item.name]
        eligible = [r for r in offered if r.get("selectable")]
        from ipsol_rfq_manager.opportunity_procurement import _stock_qty
        requested = _stock_qty(item)
        maximum = max([flt(r.get("qty")) * flt(r.get("conversion_factor") or 1) for r in eligible], default=0)
        coverage.append({"opportunity_item": item.name, "item_code": item.item_code, "description": item.description,
                         "requested_qty": item.qty, "uom": item.uom, "suppliers": len({r["supplier"] for r in offered}),
                         "compliant": len({r["supplier"] for r in eligible}),
                         "coverage": "Covered" if maximum >= requested and requested > 0 else "Partial" if maximum > 0 else "Missing"})
    quotations = _linked("Quotation", opportunity)
    for quotation in quotations:
        quotation["actions"] = _quotation_actions(quotation.name)
        quotation["can_email"] = bool(frappe.has_permission("Quotation", "email", doc=quotation.name))
    costing = _linked("IPSOL Confidential Costing", opportunity)
    return {"opportunity": opportunity, "company": opp.get("company"), "status": opp.status,
            "inquiry_items": len(opp.get("items") or []), "procurement_available": bool(procurement),
            "rfqs": data["rfqs"], "offers": data["offers"], "coverage": coverage,
            "unmapped_offers": sum(not r.get("opportunity_item") for r in rows),
            "quotations": quotations, "sales_orders": _linked("Sales Order", opportunity),
            "purchase_orders": _linked("Purchase Order", opportunity), "shipments": _linked("IPSOL Shipment", opportunity),
            "activities": _linked("IPSOL Sales Activity", opportunity), "costings": costing,
            "intercompany": _linked("IPSOL Intercompany Deal", opportunity)}


@frappe.whitelist()
def submit_quotation(opportunity, quotation, action=None, expected_modified=None):
    from frappe.model.workflow import get_workflow_name, apply_workflow
    opp = frappe.get_doc("Opportunity", opportunity)
    opp.check_permission("read")
    frappe.get_doc("Quotation", quotation).check_permission("read")
    frappe.db.get_value("Quotation", quotation, "name", for_update=True)
    doc = frappe.get_doc("Quotation", quotation)
    if doc.opportunity != opportunity or doc.company != opp.company or doc.docstatus == 2:
        frappe.throw("Select a current quotation belonging to this Opportunity and company.")
    if expected_modified and str(doc.modified) != str(expected_modified):
        frappe.throw("This quotation changed after you opened the Control Center. Refresh and review it before continuing.")
    if get_workflow_name("Quotation"):
        if not action:
            frappe.throw("Choose an authorized workflow action from the Control Center.")
        doc = apply_workflow(doc.as_dict(), action)
    else:
        if doc.docstatus != 0:
            frappe.throw("This quotation has already been submitted.")
        if action not in (None, "Submit"):
            frappe.throw("Invalid quotation action.")
        doc.check_permission("submit")
        doc.submit()
    # ERPNext's quotation controller owns the Opportunity status transition.
    return {"name": doc.name, "docstatus": doc.docstatus, "status": doc.status,
            "opportunity_status": frappe.db.get_value("Opportunity", opportunity, "status")}


@frappe.whitelist()
def quotation_email_context(opportunity, quotation):
    opp = frappe.get_doc("Opportunity", opportunity)
    opp.check_permission("read")
    doc = frappe.get_doc("Quotation", quotation)
    doc.check_permission("read")
    doc.check_permission("email")
    if doc.opportunity != opportunity or doc.company != opp.company or doc.docstatus != 1:
        frappe.throw("Submit this Opportunity's quotation before preparing the customer offer email.")
    from ipsol_rfq_manager.unified_conversations import compose_context
    result = compose_context("Quotation", quotation)
    return result
