"""Action Center: what each person must do now, worked out from live data.

Every action has an owner, a due date, a level (overdue / today / soon) and a
link to the document to open. Nothing is stored: the list is rebuilt from the
documents, so an action disappears as soon as the work is done.
"""

import frappe
from frappe.utils import add_days, flt, getdate, nowdate

OPEN_CASES = ("New Inquiry", "Under Review", "Under RFQ", "Quotations Receiving", "Comparison Ready",
              "Awaiting Approval", "Offer Submitted", "Under Negotiation", "Offer Expired")
STALL_DAYS = 5


def _level(due, today):
    if due is None:
        return "soon"
    days = (getdate(due) - today).days
    return "overdue" if days < 0 else "today" if days == 0 else "soon"


def _add(out, owner, title, detail, doctype, name, due, today, kind):
    out.append({"owner": owner or "", "title": title, "detail": detail, "doctype": doctype, "name": name,
                "due": str(getdate(due)) if due else "", "level": _level(due, today), "kind": kind})


def collect(today=None):
    today = getdate(today or nowdate())
    out = []
    soon = add_days(today, 2)

    # 1. Inquiries: customer deadline near and no offer submitted yet.
    for o in frappe.get_all("Opportunity",
                            filters={"custom_case_status": ["in", list(OPEN_CASES[:6]) + ["Offer Expired"]]},
                            fields=["name", "customer_name", "opportunity_owner", "custom_case_status",
                                    "custom_customer_quotation_deadline", "custom_case_status_since", "company"],
                            limit=2000):
        deadline = o.custom_customer_quotation_deadline
        status = o.custom_case_status
        if status == "Offer Expired":
            continue   # owner rule: no validity / expiry follow-ups; revalidate at PO issuance
        if deadline and getdate(deadline) <= getdate(soon):
            _add(out, o.opportunity_owner, f"Submit offer to {o.customer_name} by {getdate(deadline)}",
                 f"Case is at '{status}'", "Opportunity", o.name, deadline, today, "deadline")
        elif status in ("New Inquiry", "Under Review") and o.custom_case_status_since and \
                (today - getdate(o.custom_case_status_since)).days >= 1:
            _add(out, o.opportunity_owner, f"Send RFQ to suppliers for {o.customer_name}",
                 f"'{status}' since {getdate(o.custom_case_status_since)}", "Opportunity", o.name,
                 add_days(getdate(o.custom_case_status_since), 1), today, "case")
        elif status == "Comparison Ready":
            _add(out, o.opportunity_owner, f"Offers are in: prepare costing and quotation for {o.customer_name}",
                 "", "Opportunity", o.name, deadline or today, today, "case")

    # 2. Cases stalled (no status change for STALL_DAYS) in the working stages.
    for o in frappe.get_all("Opportunity", filters={"custom_case_status": ["in", ["Under RFQ", "Quotations Receiving",
                                                                                   "Under Negotiation",
                                                                                   "PO Received (Won)",
                                                                                   "Purchase Ordered"]],
                                                     "custom_case_status_since": ["<", add_days(today, -STALL_DAYS)]},
                            fields=["name", "customer_name", "opportunity_owner", "custom_case_status",
                                    "custom_case_status_since"], limit=1000):
        _add(out, o.opportunity_owner, f"Case stuck at '{o.custom_case_status}': {o.customer_name}",
             f"No progress since {getdate(o.custom_case_status_since)}", "Opportunity", o.name,
             add_days(getdate(o.custom_case_status_since), STALL_DAYS), today, "stalled")

    _agent_questions(out, today)

    # 3. Quotations waiting for approval (approver) - from the workflow.
    if frappe.get_meta("Quotation").has_field("workflow_state"):
        from ipsol_comms.services.quotation import _approvers
        approvers = _approvers()
        for q in pending_quotations():
            for user in approvers:
                _add(out, user, f"Approve quotation for {q.customer_name}",
                     f"{q.currency} {flt(q.grand_total):,.2f}", "Quotation", q.name, getdate(q.modified), today,
                     "approval")

    # 4. Orders: no purchase order 2 days after the sales order; delivery date near / passed.
    for so in frappe.get_all("Sales Order", filters={"docstatus": 1, "status": ["not in", ["Completed", "Closed"]]},
                             fields=["name", "customer_name", "owner", "transaction_date", "delivery_date",
                                     "per_delivered", "per_billed", "company", "trade_file"], limit=2000):
        has_po = frappe.db.exists("Purchase Order Item", {"sales_order": so.name, "docstatus": 1})
        shipments = frappe.get_all("Shipment File", filters={"sales_order": so.name, "status": ["!=", "Cancelled"]},
                                   pluck="status")
        shipped = any(s in ("Shipped", "Arrived", "Delivered") for s in shipments)
        case_status = frappe.db.get_value("Opportunity", {"custom_case_no": so.trade_file}, "custom_case_status") \
            if so.get("trade_file") else None
        if case_status == "On Hold":
            continue
        # goods already moving, or billed in full (bought back-to-back outside ERPNext): nothing left to order
        ordered = has_po or shipments or flt(so.per_billed) >= 100 or flt(so.per_delivered) >= 100
        if not ordered and (today - getdate(so.transaction_date)).days >= 2:
            _add(out, so.owner, f"Place purchase order for {so.customer_name}", f"Order {so.name}",
                 "Sales Order", so.name, add_days(getdate(so.transaction_date), 2), today, "order")
        if so.delivery_date and flt(so.per_delivered) < 100 and not shipped and \
                getdate(so.delivery_date) <= add_days(today, 7):
            _add(out, so.owner, f"Delivery due to {so.customer_name} on {getdate(so.delivery_date)}",
                 "Ship or deliver, or agree a new date with the customer", "Sales Order", so.name,
                 so.delivery_date, today, "delivery")

    # 5. Purchase orders: supplier ready date passed and nothing shipped.
    for po in frappe.get_all("Purchase Order", filters={"docstatus": 1, "status": ["in", ["To Receive and Bill",
                                                                                          "To Receive"]],
                                                         "schedule_date": ["<=", soon]},
                             fields=["name", "supplier_name", "owner", "schedule_date"], limit=1000):
        _add(out, po.owner, f"Chase {po.supplier_name}: goods due {getdate(po.schedule_date)}", f"PO {po.name}",
             "Purchase Order", po.name, po.schedule_date, today, "supplier")

    # 6. Money in: overdue invoices, advances due, CAD unpaid.
    for si in frappe.get_all("Sales Invoice", filters={"docstatus": 1, "outstanding_amount": [">", 0],
                                                        "due_date": ["<=", soon]},
                             fields=["name", "customer_name", "owner", "due_date", "outstanding_amount", "currency"],
                             limit=2000):
        _add(out, si.owner, f"Collect payment from {si.customer_name}",
             f"{si.currency} {flt(si.outstanding_amount):,.2f} due {getdate(si.due_date)}", "Sales Invoice",
             si.name, si.due_date, today, "payment")
    for adv in frappe.get_all("Advance Payment", filters={"status": ["in", ["Awaiting Advance", "Balance Due"]]},
                              fields=["name", "customer", "owner", "status", "advance_due_date", "balance_due_date",
                                      "outstanding", "currency"], limit=1000):
        due = adv.advance_due_date if adv.status == "Awaiting Advance" else adv.balance_due_date
        if due and getdate(due) <= getdate(soon):
            _add(out, adv.owner, f"Get {'advance' if adv.status == 'Awaiting Advance' else 'balance'} "
                                 f"from {adv.customer}", f"{adv.currency} {flt(adv.outstanding):,.2f} outstanding",
                 "Advance Payment", adv.name, due, today, "payment")
    for cad in frappe.get_all("CAD Collection", filters={"status": ["in", ["Documents Sent to Bank",
                                                                             "Accepted by Drawee"]],
                                                          "documents_sent_on": ["<=", add_days(today, -7)]},
                              fields=["name", "customer", "owner", "documents_sent_on"], limit=1000):
        _add(out, cad.owner, f"CAD unpaid: chase the collecting bank for {cad.customer}",
             f"Documents sent {getdate(cad.documents_sent_on)}", "CAD Collection", cad.name,
             add_days(getdate(cad.documents_sent_on), 7), today, "payment")

    # 7. LC dates.
    for lc in frappe.get_all("Letter of Credit", filters={"status": ["in", ["Received", "Amendment Requested",
                                                                             "Amended"]]},
                             fields=["name", "customer", "owner", "latest_shipment_date", "expiry_date"], limit=1000):
        for label, date in (("latest shipment", lc.latest_shipment_date), ("expiry", lc.expiry_date)):
            if date and getdate(date) <= add_days(today, 14):
                _add(out, lc.owner, f"LC {lc.name} ({lc.customer}): {label} {getdate(date)}",
                     "Ship and present documents in time, or request an amendment", "Letter of Credit",
                     lc.name, date, today, "lc")

    # 8. Indents: commission to invoice.
    for ind in frappe.get_all("Indent Order", filters={"status": "Customer Paid Principal", "sales_invoice": ["is", "not set"]},
                              fields=["name", "customer_name", "owner", "customer_paid_on"], limit=500):
        _add(out, ind.owner, f"Raise commission invoice ({ind.customer_name})", "", "Indent Order", ind.name,
             ind.customer_paid_on or today, today, "indent")

    # 9. Outreach: replies and inquiries per company; calls as one line per caller.
    if frappe.db.table_exists("Outreach Account"):
        _outreach(out, today)

    order = {"overdue": 0, "today": 1, "soon": 2}
    out.sort(key=lambda a: (order[a["level"]], a["due"] or "9999"))
    return out


def _outreach(out, today):
    from ipsol_comms.services.outreach import calls_due
    rows, visits = calls_due(today)
    per_caller = {}
    for r in rows:
        if r.status in ("Replied", "Inquiry Received"):
            title = (f"{r.organization} replied: call today" if r.status == "Replied"
                     else f"Inquiry from {r.organization}: create the Opportunity")
            _add(out, r.caller, title, f"Outreach: {r.status}", "Outreach Account", r.name, r.next_call_on or today,
                 today, "outreach")
        else:
            per_caller.setdefault(r.caller, []).append(r)
    for caller, items in per_caller.items():
        late = sum(1 for r in items if getdate(r.next_call_on) < today)
        _add(out, caller, f"{len(items)} outreach calls due (open My Calls Today)",
             f"{late} from earlier days" if late else "", "Outreach Account", "", today, today, "outreach")
    tomorrow = add_days(today, 1)
    for v in visits:
        day = getdate(v.visit_on)
        if day == getdate(tomorrow):
            _add(out, v.caller, f"Visit {v.organization} tomorrow: send the WhatsApp reminder", "",
                 "Outreach Account", v.name, today, today, "outreach")
        elif day < today and not (v.visit_report or "").strip():
            _add(out, v.caller, f"Write the visit report for {v.organization}", "", "Outreach Account", v.name,
                 add_days(day, 1), today, "outreach")
    for i in frappe.get_all("Outreach Account", filters={"status": "Inquiry Received", "next_call_on": ["is", "not set"]},
                            fields=["name", "organization", "caller", "inquiry_on"], limit=500):
        _add(out, i.caller, f"Inquiry from {i.organization}: create the Opportunity", "", "Outreach Account",
             i.name, i.inquiry_on or today, today, "outreach")


def _agent_questions(out, today):
    """Claude's open questions, checks and approvals for each person."""
    if not frappe.db.table_exists("IPSOL Agent Question"):
        return
    for q in frappe.get_all("IPSOL Agent Question", filters={"status": "Open"},
                            fields=["name", "subject", "kind", "assigned_to", "case", "creation"], limit=500):
        _add(out, q.assigned_to, f"Claude asks: {q.subject}", (q.kind or "Question") + (f" · {q.case}" if q.case else ""),
             "IPSOL Agent Question", q.name, today, today, "claude")


def superseded(q):
    """A draft quotation is dead once a later quotation of the same case was submitted."""
    if not q.get("opportunity"):
        return False
    return bool(frappe.db.exists("Quotation", {"opportunity": q.opportunity, "docstatus": 1,
                                               "creation": [">", q.creation]}))


def pending_quotations(filters=None, as_user=False):
    """Quotations really waiting for Ahmad's approval (Pending Approval, not superseded)."""
    f = {"docstatus": 0}
    if frappe.get_meta("Quotation").has_field("workflow_state"):
        f["workflow_state"] = "Pending Approval"
    f.update(filters or {})
    getter = frappe.get_list if as_user else frappe.get_all
    rows = getter("Quotation", filters=f, fields=["name", "customer_name", "grand_total", "currency", "modified",
                                                 "opportunity", "creation", "company"], limit_page_length=500)
    return [q for q in rows if not superseded(q)]


def _managers():
    from ipsol_comms.services.quotation import _approvers
    return set(_approvers()) | {"Administrator"}


@frappe.whitelist()
def my_actions(scope="mine"):
    user = frappe.session.user
    actions = collect()
    if scope != "all" or user not in _managers() and "System Manager" not in frappe.get_roles(user):
        actions = [a for a in actions if a["owner"] == user]
    readable = []
    for a in actions:
        if frappe.has_permission(a["doctype"], "read", user=user):
            readable.append(a)
    counts = {level: sum(1 for a in readable if a["level"] == level) for level in ("overdue", "today", "soon")}
    return {"actions": readable[:300], "counts": counts}


@frappe.whitelist()
def badge():
    key = f"ipsol-actions-badge|{frappe.session.user}"
    cached = frappe.cache().get_value(key)
    if cached:
        return cached
    data = my_actions()
    result = {"urgent": data["counts"]["overdue"] + data["counts"]["today"], "counts": data["counts"],
              "top": [a for a in data["actions"] if a["level"] in ("overdue", "today")][:6]}
    frappe.cache().set_value(key, result, expires_in_sec=300)
    return result


def daily_digest():
    """Morning summary in each person's ERPNext notifications."""
    by_owner = {}
    for a in collect():
        if a["owner"]:
            by_owner.setdefault(a["owner"], []).append(a)
    for user, items in by_owner.items():
        urgent = [a for a in items if a["level"] in ("overdue", "today")]
        if not urgent or not frappe.db.get_value("User", user, "enabled"):
            continue
        lines = "".join(f"<li><b>{frappe.utils.escape_html(a['title'])}</b> - {a['doctype']} {a['name']}</li>"
                        for a in urgent[:10])
        frappe.get_doc({"doctype": "Notification Log", "for_user": user, "type": "Alert",
                        "subject": f"{len(urgent)} urgent action(s) today - open the Action Center",
                        "email_content": f"<ul>{lines}</ul>", "document_type": urgent[0]["doctype"],
                        "document_name": urgent[0]["name"]}).insert(ignore_permissions=True)
    frappe.db.commit()


def close_paid_cases():
    """A case that is fully paid is closed: its Opportunity is marked Closed."""
    for name in frappe.get_all("Opportunity", filters={"custom_case_status": "Closed - Paid",
                                                       "status": ["not in", ["Closed", "Lost", "Converted"]]},
                               pluck="name", limit=1000):
        frappe.db.set_value("Opportunity", name, "status", "Closed", update_modified=False)
    frappe.db.commit()
