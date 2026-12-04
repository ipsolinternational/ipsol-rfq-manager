import re
import frappe
from frappe.utils import getdate, today
from ipsol_rfq_manager.opportunity_procurement import supplier_offers, compare_items
from ipsol_rfq_manager.customer_conversations import message

@frappe.whitelist()
def suggest_response(doctype, name, communication):
    data = message(doctype, name, communication)
    return classify_text(frappe.utils.strip_html(data.get("content") or ""))

def classify_text(text):
    rules = [
        ("Not Our Product", r"not (?:our product|in our scope)|do not manufacture|not a supplier"),
        ("No Stock", r"out of stock|no stock|not in stock"),
        ("No Quote", r"unable to quote|cannot quote|decline to quote"),
        ("Technical Clarification", r"please (?:confirm|clarify|provide)|kindly (?:confirm|clarify|provide)"),
        ("Quotation Received", r"attached (?:our |the )?(?:quotation|offer)|please find (?:our |the )?quotation"),
        ("Will Quote", r"will quote|will send (?:our |the )?quotation")
    ]
    matches = [label for label, pattern in rules if re.search(pattern, text, re.I)]
    return {"suggestions": matches, "requires_review": True, "method": "keyword rules"}

@frappe.whitelist()
def procurement_actions(opportunity):
    data = supplier_offers(opportunity)
    actions = []
    for offer in data["offers"]:
        doc = frappe.get_doc("Supplier Quotation", offer.name)
        doc.check_permission("read")
        if doc.docstatus == 0:
            actions.append({"document":doc.name,"action":"Review draft and enter supplier prices"})
        elif doc.get("valid_till") and getdate(doc.valid_till) < getdate(today()):
            actions.append({"document":doc.name,"action":"Supplier offer expired; request updated validity"})
    return {"actions":actions,"lowest_comparable":[r for r in compare_items(opportunity) if r["lowest_comparable"]],"method":"rule-based","requires_review":True}


@frappe.whitelist()
def supplier_suggestion(rfq, supplier, communication):
    from ipsol_rfq_manager.supplier_development import context
    context(rfq, supplier)
    doc = frappe.get_doc("Communication", communication)
    doc.check_permission("read")
    if doc.reference_doctype != "Request for Quotation" or doc.reference_name != rfq or doc.sent_or_received != "Received" or doc.get("custom_rfq_supplier") != supplier:
        frappe.throw("Explicitly link the incoming email to this RFQ supplier first.")
    return classify_text(frappe.utils.strip_html(doc.content or ""))

