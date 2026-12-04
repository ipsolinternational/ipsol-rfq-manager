"""Compatibility API for older app screens; implementation lives in the app."""
import frappe
from ipsol_rfq_manager.unified_conversations import headers, message, set_read


def deal_context(doctype, name):
    from ipsol_rfq_manager.unified_conversations import context
    ctx = context(doctype, name)
    opportunity = next((n for dt, n in ctx["docs"] if dt == "Opportunity"), None)
    return opportunity, [n for dt, n in ctx["docs"] if dt == "Quotation"]


def linked_filters(opportunity, quotations):
    result = []
    if opportunity:
        result.extend([{"reference_doctype": "Opportunity", "reference_name": opportunity}, {"custom_deal_opportunity": opportunity}])
    if quotations:
        result.append({"reference_doctype": "Quotation", "reference_name": ["in", quotations]})
    return result


def _names(value):
    if isinstance(value, list):
        values = value
    elif isinstance(value, str) and value.lstrip().startswith("["):
        values = frappe.parse_json(value)
    else:
        values = (value or "").split(",")
    if not isinstance(values, list) or len(values) > 200 or any(not isinstance(name, str) for name in values):
        frappe.throw("Select at most 200 communication IDs.")
    return list(dict.fromkeys(name.strip() for name in values if name.strip()))


@frappe.whitelist(methods=["POST"])
def sync_deal_emails(opportunity=None, link_names=None, mark_read=None, doctype=None, name=None, communications=None, read=1):
    """Compatible replacement for the historical sync_deal_emails Server Script."""
    from ipsol_rfq_manager.unified_conversations import context, set_link, _all_headers, _counts
    doctype = doctype or "Opportunity"
    name = name or opportunity
    ctx = context(doctype, name)
    ctx["doc"].check_permission("write")
    if doctype != "Opportunity" and link_names:
        frappe.throw("Link customer emails from their Opportunity.")
    linked, marked = [], []
    for communication in _names(link_names):
        # Legacy scripts cannot bypass party/company matching by supplying an
        # arbitrary reason; unfamiliar contacts require the reviewed new UI.
        set_link(doctype, name, communication, "include")
        comm = frappe.get_doc("Communication", communication)
        comm.check_permission("write")
        comm.custom_deal_opportunity = name
        comm.save()
        linked.append(communication)
    for communication in _names(communications if communications is not None else mark_read):
        set_read(doctype, name, communication, read=read)
        marked.append(communication)
    counts = _counts(_all_headers(ctx), "customer")
    return {"ok": True, "linked_names": linked, "marked_names": marked, "updated": marked, "custom_unread_emails": counts["unread"], "custom_emails_today": counts["today"], "custom_last_email_received": counts["last_received"]}


@frappe.whitelist(methods=["POST"])
def link_quotation_to_opportunity(quotation, opportunity=None):
    quote = frappe.get_doc("Quotation", quotation)
    quote.check_permission("write")
    opportunity = opportunity or quote.get("opportunity")
    if not opportunity:
        return {"ok": False, "reason": "Select the Opportunity explicitly."}
    opp = frappe.get_doc("Opportunity", opportunity)
    opp.check_permission("read")
    if quote.docstatus != 0:
        frappe.throw("Only draft customer quotations can be linked.")
    if quote.company != opp.company or quote.quotation_to != opp.opportunity_from or quote.party_name != opp.party_name:
        frappe.throw("Quotation and Opportunity must have the same company and customer or lead.")
    if quote.opportunity and quote.opportunity != opportunity:
        frappe.throw("This quotation already belongs to another Opportunity.")
    quote.opportunity = opportunity
    quote.save()
    from ipsol_rfq_manager.customer_counters import queue_context
    queue_context("Opportunity", opportunity)
    return {"ok": True, "opportunity": opportunity}

__all__ = ["headers", "message", "set_read", "deal_context", "linked_filters", "sync_deal_emails", "link_quotation_to_opportunity"]
