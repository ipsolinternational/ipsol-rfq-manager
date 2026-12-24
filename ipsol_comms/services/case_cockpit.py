"""Case Cockpit: one screen for the whole inquiry - trading or indent.

Stage checklist (what is done, what is next and which tab does it), money in / out,
profit (trading) or commission (indent), open items for the team and deadlines.
Everything is read from the documents the other tabs already create; nothing is stored here.
"""

import frappe
from frappe.utils import flt, getdate, nowdate

from ipsol_comms.services.common import can_see_pricing, safe_scope

from ipsol_comms.services.cockpit_calc import TABS, stages


def _sum(rows, field="grand_total"):
    out = {}
    for r in rows:
        out[r["currency"]] = round(out.get(r["currency"], 0) + flt(r.get(field)), 2)
    return out


@frappe.whitelist()
def case_cockpit(opportunity):
    doc = safe_scope("Opportunity", opportunity)
    from ipsol_comms.services.case_accounts import _gl
    from ipsol_comms.services.case_orders import build as orders_build
    o = orders_build(doc)
    opps, cases = o["opportunities"], o["cases"]
    case_type = doc.get("custom_case_type") or ("Indent" if o.get("indent_orders") else "Trading")

    rfqs = frappe.get_all("Request for Quotation", filters={"opportunity": ["in", opps], "docstatus": 1}, pluck="name")
    sqs = frappe.get_all("Supplier Quotation", filters={"opportunity": ["in", opps], "docstatus": 1},
                         fields=["name", "custom_ipsol_technical_status"]) if frappe.get_meta("Supplier Quotation").has_field("opportunity") else []
    acceptable = [s for s in sqs if (s.custom_ipsol_technical_status or "").startswith("Acceptable")]
    pending_replies = frappe.db.count("Request for Quotation Supplier", {"parent": ["in", rfqs],
                                      "custom_ipsol_response_status": ["in", ["", None, "Awaiting Reply"]]}) if rfqs else 0
    costing = frappe.db.exists("Costing Sheet", {"opportunity": ["in", opps]})
    q_sub = [q for q in o["quotations"] if q.docstatus == 1]
    q_draft = [q for q in o["quotations"] if q.docstatus == 0]
    so = [s for s in o["sales_orders"] if s.docstatus == 1]
    po = [p for p in o["purchase_orders"] if p.docstatus == 1]
    si = [s for s in o["sales_invoices"] if s.docstatus == 1]
    pi = [p for p in o["purchase_invoices"] if p.docstatus == 1]

    ships = []
    if cases or so or o.get("indent_orders"):
        ships = frappe.get_all("Shipment File", filters={"docstatus": ["<", 2]}, or_filters=[
            ["trade_file", "in", cases or ["-"]], ["sales_order", "in", [s.name for s in so] or ["-"]],
            ["indent_order", "in", [i.name for i in o.get("indent_orders") or []] or ["-"]]],
            fields=["name", "status", "forwarder_supplier", "mode", "shipped_on"])
    docs_open = frappe.db.count("IPSOL Shipment Document", {"parent": ["in", [s.name for s in ships]],
                                "status": "Pending"}) if ships else 0
    inds = o.get("indent_orders") or []
    dns = [x for x in o.get("delivery_notes") or [] if x.docstatus == 1]
    abbr = frappe.get_cached_value("Company", doc.company, "abbr") if doc.company else ""
    export_modes = ("Sea", "Air", "Sea or Air")
    local = abbr != "NGT" and not any(s.get("custom_shipment_mode") in export_modes for s in o["sales_orders"]) \
        and not ships
    shipped_states = ("Shipped by Principal", "Customer Paid Principal", "Commission Invoiced", "Commission Received", "Closed")

    facts = {
        "items": len(doc.get("items") or []), "customer": doc.party_name,
        "rfqs_sent": len(rfqs), "offers": len(sqs), "acceptable": len(acceptable), "costing": bool(costing),
        "quotation_submitted": bool(q_sub), "so_submitted": bool(so),
        "po_submitted": bool(po),
        "forwarder": any(s.forwarder_supplier for s in ships), "no_freight": False,
        "shipped": any(s.status in ("Shipped", "In Transit", "Delivered", "Arrived") or s.shipped_on for s in ships),
        "docs_complete": bool(ships) and docs_open == 0,
        "invoiced": bool(si), "received": bool(si) and all(flt(s.get("outstanding_amount")) <= 0 for s in si),
        "suppliers_paid": bool(pi) and all(flt(p.get("outstanding_amount")) <= 0 for p in pi),
        "local": local, "dn": bool(dns), "dn_received": bool(dns) and all(x.get("custom_received_copy") for x in dns),
        "indent_orders": bool(inds), "indent_shipped": any(i.status in shipped_states for i in inds),
        "indent_customer_paid": any(i.status in shipped_states[1:] or i.get("customer_paid_on") for i in inds),
        "commission_invoiced": any(i.get("sales_invoice") for i in inds),
        "commission_received": bool(inds) and all(i.get("sales_invoice") and flt(i.get("invoice_outstanding")) <= 0 for i in inds),
    }
    flow = stages(case_type, facts)

    pricing = can_see_pricing()
    booked, _ = _gl(cases) if pricing else ({}, [])
    money = {"customer_orders": _sum(so), "supplier_orders": _sum(po), "received": o["totals"]["received"],
             "receivable": o["totals"]["receivable"], "paid": o["totals"]["paid"], "payable": o["totals"]["payable"],
             "commission": _sum([{"currency": i.currency, "grand_total": i.get("commission_amount")} for i in inds]),
             "net_commission": _sum([{"currency": i.currency, "grand_total": i.get("net_commission")} for i in inds])}
    planned = frappe.get_all("Costing Sheet", filters={"opportunity": ["in", opps]}, order_by="creation desc", limit=1,
                             fields=["name", "currency", "total_cost", "selling_total", "margin_amount", "margin_percent"])
    if not pricing:
        money, planned = {}, []

    today = getdate(nowdate())
    alerts = []
    dl = doc.get("custom_customer_quotation_deadline")
    if dl and not q_sub:
        days = (getdate(dl) - today).days
        alerts.append({"level": "bad" if days < 0 else "warn" if days <= 2 else "info",
                       "text": f"Team deadline {getdate(dl).strftime('%d-%b')} ({'overdue' if days < 0 else f'{days} day(s) left'})"})
    if doc.get("expected_closing") and not q_sub:
        alerts.append({"level": "info", "text": f"Customer due {getdate(doc.expected_closing).strftime('%d-%b')}"})
    if pending_replies:
        alerts.append({"level": "warn", "text": f"{pending_replies} supplier(s) have not replied", "tab": TABS["rfq"]})
    if sqs and not acceptable:
        alerts.append({"level": "warn", "text": "No offer marked technically acceptable yet", "tab": TABS["cmp"]})
    if q_draft:
        alerts.append({"level": "warn", "text": f"{len(q_draft)} draft quotation(s) waiting for your review", "tab": TABS["cmp"]})
    overdue = [r for r in o["schedule"] if r.get("state") == "overdue"]
    if overdue:
        alerts.append({"level": "bad", "text": f"{len(overdue)} overdue payment(s)", "tab": TABS["ord"]})
    if docs_open:
        alerts.append({"level": "warn", "text": f"{docs_open} shipping document(s) pending", "tab": TABS["log"]})
    unsigned = [x for x in dns if not x.get("custom_received_copy") and (today - getdate(x.posting_date)).days >= 3]
    if unsigned:
        alerts.append({"level": "warn", "text": f"{len(unsigned)} delivery note(s) without the customer's signed copy",
                       "tab": TABS["ord"]})
    unread = flt(doc.get("custom_unread_emails"))
    if unread:
        alerts.append({"level": "warn", "text": f"{int(unread)} unread customer email(s)", "tab": TABS["conv"]})
    todos = frappe.get_all("ToDo", filters={"status": "Open", "reference_type": ["in", ["Opportunity", "Indent Order",
                           "Sales Order", "Request for Quotation"]], "reference_name": ["in", opps + rfqs +
                           [i.name for i in inds] + [s.name for s in so]]},
                           fields=["name", "description", "allocated_to", "date", "reference_type", "reference_name"],
                           order_by="date", limit=20)

    return {"opportunity": doc.name, "cases": cases, "case_type": case_type, "customer": doc.get("customer_name") or doc.party_name,
            "company": doc.company, "status": doc.get("custom_case_status"), "flow": flow, "money": money,
            "booked": booked, "pricing": pricing, "planned": planned[0] if planned else None, "alerts": alerts, "todos": todos,
            "counts": {"rfqs": len(rfqs), "offers": len(sqs), "acceptable": len(acceptable), "quotations": len(o["quotations"]),
                       "sales_orders": len(so), "purchase_orders": len(po), "shipments": len(ships), "indents": len(inds),
                       "delivery_notes": len(dns)}, "local": local}


@frappe.whitelist()
def set_case_type(opportunity, case_type):
    if case_type not in ("Trading", "Indent"):
        frappe.throw("Case type must be Trading or Indent.")
    doc = safe_scope("Opportunity", opportunity, "write")
    frappe.db.set_value("Opportunity", doc.name, "custom_case_type", case_type)
    return case_type
