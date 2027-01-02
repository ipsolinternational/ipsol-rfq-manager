"""Case number (Trade File), automatic case status and its history.

Every hook here is wrapped so a status problem never blocks an employee's
save or submit: errors are written to the Error Log instead.
"""

import frappe
from frappe.utils import getdate, now_datetime, nowdate

from ipsol_comms.services.case_status import (
    ALL_STATUSES, FINAL, MANUAL_EXITS, STAGES, comparison_ready, decide, rank_of,
)

LOG_DOCTYPE = "IPSOL Case Status Log"
DIM_FIELD = "trade_file"


# ---------------------------------------------------------------- resolution
def _first(doctype, filters, field):
    rows = frappe.get_all(doctype, filters=filters, pluck=field, limit=1)
    return rows[0] if rows else None


def _item_values(doc, field):
    return [row.get(field) for row in (doc.get("items") or []) if row.get(field)]


def opportunity_for(doc, depth=0):
    """Find the Opportunity a document belongs to, following its links."""
    if depth > 4 or not doc:
        return None
    dt = doc.doctype
    if dt == "Opportunity":
        return doc.name
    tf = doc.get(DIM_FIELD)
    if tf:
        opp = frappe.db.get_value("Trade File", tf, "opportunity")
        if opp:
            return opp
    if doc.get("opportunity"):
        return doc.opportunity

    def via(doctype, names):
        for name in names:
            if frappe.db.exists(doctype, name):
                found = opportunity_for(frappe.get_doc(doctype, name), depth + 1)
                if found:
                    return found
        return None

    if dt == "Supplier Quotation":
        return via("Request for Quotation", set(_item_values(doc, "request_for_quotation")))
    if dt == "Sales Order":
        return via("Quotation", set(_item_values(doc, "prevdoc_docname")))
    if dt == "Purchase Order":
        return via("Sales Order", set(_item_values(doc, "sales_order"))) or \
            via("Supplier Quotation", set(_item_values(doc, "supplier_quotation")))
    if dt == "Delivery Note":
        return via("Sales Order", set(_item_values(doc, "against_sales_order")))
    if dt == "Sales Invoice":
        return via("Sales Order", set(_item_values(doc, "sales_order"))) or \
            via("Delivery Note", set(_item_values(doc, "delivery_note")))
    if dt == "Purchase Invoice":
        return via("Purchase Order", set(_item_values(doc, "purchase_order")))
    if dt in ("Letter of Credit", "CAD Collection", "Advance Payment", "Shipment File"):
        return via("Sales Order", [doc.sales_order] if doc.get("sales_order") else [])
    if dt == "Payment Entry":
        names = {r.reference_name for r in (doc.get("references") or [])
                 if r.reference_doctype == "Sales Invoice"}
        return via("Sales Invoice", names)
    return None


# ------------------------------------------------------------------ case no.
def ensure_trade_file(opp, existing_no=None):
    """Give the Opportunity its case number (Trade File) once: the number of
    CRM-OPP-2026-00120 is 2026-00120."""
    if isinstance(opp, str):
        opp = frappe.get_doc("Opportunity", opp)
    if opp.get("custom_case_no"):
        return opp.custom_case_no
    tf = frappe.get_doc({
        "doctype": "Trade File", "case_no": (existing_no or "").strip() or None,
        "opportunity": opp.name, "company": opp.company,
        "customer_name": opp.get("customer_name") or opp.get("party_name") or opp.get("title"),
        "opened_on": getdate(opp.creation) if opp.get("creation") else nowdate(),
        "owner_user": opp.get("opportunity_owner"),
    }).insert(ignore_permissions=True)
    opp.db_set("custom_case_no", tf.name, update_modified=False)
    return tf.name


def fill_trade_file(doc, method=None):
    """validate hook: carry the case number onto the document and its lines."""
    try:
        meta = frappe.get_meta(doc.doctype)
        if not meta.has_field(DIM_FIELD):
            return
        if not doc.get(DIM_FIELD):
            opp = opportunity_for(doc)
            case_no = frappe.db.get_value("Opportunity", opp, "custom_case_no") if opp else None
            if case_no:
                doc.set(DIM_FIELD, case_no)
        if doc.get(DIM_FIELD):
            for table in ("items", "taxes"):
                for row in doc.get(table) or []:
                    if frappe.get_meta(row.doctype).has_field(DIM_FIELD) and not row.get(DIM_FIELD):
                        row.set(DIM_FIELD, doc.get(DIM_FIELD))
    except Exception:
        frappe.log_error(title="IPSOL case number fill failed")


# --------------------------------------------------------------------- facts
def collect_facts(opp):
    today = nowdate()
    f = {"today": today}
    f["has_owner"] = bool(opp.get("opportunity_owner") or (opp.get("_assign") or "[]") != "[]")
    f["has_rfq_no"] = bool(opp.get("custom_customer_rfq_number"))
    f["has_deadline"] = bool(opp.get("custom_customer_quotation_deadline"))
    f["erp_lost"] = opp.get("status") == "Lost"
    f["manual_exit"] = opp.get("custom_case_exit")
    f["manual_exit_rank"] = opp.get("custom_case_exit_rank")
    f["manual_floor"] = rank_of(opp.get("custom_case_floor")) if opp.get("custom_case_floor") else 0

    rfqs = frappe.get_all("Request for Quotation", filters={"opportunity": opp.name, "docstatus": 1},
                          fields=["name", "custom_ipsol_supplier_deadline"])
    f["rfqs_submitted"] = len(rfqs)
    rfq_names = [r.name for r in rfqs]
    sq = set(frappe.get_all("Supplier Quotation", filters={"opportunity": opp.name, "docstatus": ["<", 2]},
                            pluck="name"))
    if rfq_names:
        sq |= set(frappe.get_all("Supplier Quotation Item",
                                 filters={"request_for_quotation": ["in", rfq_names], "docstatus": ["<", 2]},
                                 pluck="parent"))
    offers = len(sq)
    ready = False
    for rfq in rfqs:
        rows = frappe.get_all("Request for Quotation Supplier", filters={"parent": rfq.name},
                              fields=["custom_ipsol_response_status", "quote_status"])
        offers += sum(1 for r in rows if r.custom_ipsol_response_status == "Quotation Received")
        passed = bool(rfq.custom_ipsol_supplier_deadline) and str(rfq.custom_ipsol_supplier_deadline) < today
        if comparison_ready([(r.custom_ipsol_response_status, r.quote_status) for r in rows], passed):
            ready = True
    f["offers"] = offers
    f["comparison_ready"] = ready

    if frappe.get_meta("Quotation").has_field("workflow_state"):
        f["awaiting_approval"] = bool(frappe.get_all(
            "Quotation", filters={"opportunity": opp.name, "docstatus": 0, "workflow_state": "Pending Approval"},
            limit=1))
    quotes = frappe.get_all("Quotation", filters={"opportunity": opp.name, "docstatus": 1},
                            fields=["name", "valid_till", "modified"], order_by="modified asc")
    f["quotes_submitted"] = len(quotes)
    if quotes:
        f["quote_valid_till"] = max((q.valid_till for q in quotes if q.valid_till), default=None)
        negotiation = len(quotes) > 1
        if not negotiation:
            replies = frappe.db.sql("""
                select count(*) from `tabIPSOL Conversation Link` l
                join `tabCommunication` c on c.name = l.communication
                where l.scope_doctype = 'Opportunity' and l.scope_name = %s
                  and l.state = 'Included' and ifnull(l.is_internal, 0) = 0
                  and c.sent_or_received = 'Received' and c.communication_date > %s
            """, (opp.name, quotes[0].modified))[0][0]
            negotiation = bool(replies)
        f["negotiation"] = negotiation

    indents = frappe.get_all("Indent Order", filters={"opportunity": opp.name, "status": ["!=", "Cancelled"]},
                             pluck="status") if frappe.db.table_exists("Indent Order") else []
    if indents:
        f["so_submitted"] = True
        f["shipped"] = any(s != "Order Placed with Principal" for s in indents)
        f["invoiced"] = any(s in ("Commission Invoiced", "Commission Received") for s in indents)
        f["paid"] = all(s == "Commission Received" for s in indents)
        return f
    quote_names = [q.name for q in quotes]
    sos = set()
    if quote_names:
        sos |= set(frappe.get_all("Sales Order Item",
                                  filters={"prevdoc_docname": ["in", quote_names], "docstatus": 1}, pluck="parent"))
    case_no = opp.get("custom_case_no")
    if case_no and frappe.get_meta("Sales Order").has_field(DIM_FIELD):
        sos |= set(frappe.get_all("Sales Order", filters={DIM_FIELD: case_no, "docstatus": 1}, pluck="name"))
    sos = list(sos)
    f["so_submitted"] = bool(sos)
    if sos:
        f["po_submitted"] = bool(frappe.get_all("Purchase Order Item",
                                                filters={"sales_order": ["in", sos], "docstatus": 1}, limit=1))
        f["delivered"] = bool(frappe.get_all("Delivery Note Item",
                                             filters={"against_sales_order": ["in", sos], "docstatus": 1}, limit=1))
        shipments = frappe.get_all("Shipment File", filters={"sales_order": ["in", sos]}, pluck="status")
        f["shipped"] = any(s in ("Shipped", "Arrived", "Delivered") for s in shipments)
        if any(s in ("Arrived", "Delivered") for s in shipments):
            f["delivered"] = True
        invoices = list(set(frappe.get_all("Sales Invoice Item",
                                           filters={"sales_order": ["in", sos], "docstatus": 1}, pluck="parent")))
        f["invoiced"] = bool(invoices)
        if invoices:
            f["paid"] = not frappe.get_all("Sales Invoice",
                                           filters={"name": ["in", invoices], "outstanding_amount": [">", 0]}, limit=1)
    # Invoices raised straight on the case number (orders handled before ERPNext, commission
    # invoices to principals): an invoice means the case was won and invoiced.
    if case_no and frappe.get_meta("Sales Invoice").has_field(DIM_FIELD):
        direct = frappe.get_all("Sales Invoice", filters={DIM_FIELD: case_no, "docstatus": 1},
                                fields=["name", "outstanding_amount"])
        if direct:
            f["invoiced"] = True
            f["paid"] = f.get("paid", True) and all((d.outstanding_amount or 0) <= 0.01 for d in direct)
    # Purchase Orders placed directly for the case (own stock, or before the Sales Order):
    # linked by supplier quotation, by case number, or by the case's own item codes.
    if not f.get("po_submitted"):
        from ipsol_comms.services.case_status import case_item_codes
        pos = set()
        if sq:
            pos |= set(frappe.get_all("Purchase Order Item", filters={"supplier_quotation": ["in", list(sq)],
                                                                      "docstatus": 1}, pluck="parent"))
        if case_no and frappe.get_meta("Purchase Order").has_field(DIM_FIELD):
            pos |= set(frappe.get_all("Purchase Order", filters={DIM_FIELD: case_no, "docstatus": 1}, pluck="name"))
        codes = case_item_codes([i.item_code for i in (opp.get("items") or [])], case_no)
        if codes:
            pos |= set(frappe.get_all("Purchase Order Item", filters={"item_code": ["in", codes], "docstatus": 1},
                                      pluck="parent"))
        if pos:
            f["po_submitted"] = True
            if not sos and frappe.get_all("Purchase Receipt Item", filters={"purchase_order": ["in", list(pos)],
                                                                             "docstatus": 1}, limit=1):
                f["delivered"] = True   # own stock: goods received into our warehouse
    return f


# -------------------------------------------------------------------- record
def _log(opp_name, status, source=None, note=None):
    idx = (frappe.db.sql("select max(idx) from `tab%s` where parent=%%s" % LOG_DOCTYPE, opp_name)[0][0] or 0) + 1
    row = frappe.get_doc({
        "doctype": LOG_DOCTYPE, "parent": opp_name, "parenttype": "Opportunity",
        "parentfield": "custom_case_history", "idx": idx,
        "status": status, "changed_on": now_datetime(), "changed_by": frappe.session.user,
        "source_doctype": source[0] if source else None, "source_name": source[1] if source else None,
        "note": (note or "")[:500] or None,
    })
    row.db_insert()


def recompute(opp_name, source=None, note=None):
    """Work out the case status from the documents and store any change."""
    if not opp_name or not frappe.db.exists("Opportunity", opp_name):
        return None
    opp = frappe.get_doc("Opportunity", opp_name)
    rank, status = decide(collect_facts(opp))
    if opp.get("custom_case_exit") and status not in MANUAL_EXITS:
        # A forward step cleared a manual exit.
        opp.db_set({"custom_case_exit": None, "custom_case_exit_rank": 0}, update_modified=False)
    if status != opp.get("custom_case_status"):
        opp.db_set({"custom_case_status": status, "custom_case_status_since": now_datetime()},
                   update_modified=False)
        _log(opp.name, status, source, note)
        if opp.get("custom_case_no"):
            frappe.db.set_value("Trade File", opp.custom_case_no, "case_status", status, update_modified=False)
        frappe.publish_realtime("ipsol_case_status", {"opportunity": opp.name, "status": status},
                                after_commit=True)
    return status


def _safe(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception:
        frappe.log_error(title="IPSOL case status update failed")


# --------------------------------------------------------------------- hooks
def on_document_event(doc, method=None):
    """on_submit / on_cancel / after_insert of linked documents."""
    def run():
        opp = opportunity_for(doc)
        if opp:
            recompute(opp, source=(doc.doctype, doc.name))
    _safe(run)


def on_opportunity_insert(doc, method=None):
    def run():
        ensure_trade_file(doc)
        recompute(doc.name, source=("Opportunity", doc.name))
    _safe(run)


def on_opportunity_update(doc, method=None):
    def run():
        if not doc.get("opportunity_owner") and (doc.get("_assign") or "[]") != "[]":
            owner = frappe.parse_json(doc._assign)[0]
            doc.db_set("opportunity_owner", owner, update_modified=False)
        recompute(doc.name, source=("Opportunity", doc.name))
    _safe(run)


def on_todo_insert(doc, method=None):
    """Round-robin assignment fills the Opportunity Owner when it is empty."""
    def run():
        if doc.reference_type != "Opportunity" or not doc.allocated_to:
            return
        if not frappe.db.get_value("Opportunity", doc.reference_name, "opportunity_owner"):
            frappe.db.set_value("Opportunity", doc.reference_name, "opportunity_owner",
                                doc.allocated_to, update_modified=False)
        recompute(doc.reference_name, source=("ToDo", doc.name))
    _safe(run)


def on_conversation_link(doc, method=None):
    def run():
        if doc.scope_doctype == "Opportunity":
            recompute(doc.scope_name, source=("Communication", doc.communication))
    _safe(run)


def daily_refresh():
    """Deadlines and offer validity change with the date, not with a save."""
    names = frappe.get_all("Opportunity", filters={"custom_case_status": ["not in", list(FINAL)]},
                           pluck="name", limit=2000)
    for name in names:
        _safe(recompute, name, note="Daily check")
    frappe.db.commit()


def initialize_all():
    """One-time: give every existing Opportunity its current status."""
    for name in frappe.get_all("Opportunity", pluck="name", limit=0):
        _safe(recompute, name, note="Status recorded at go-live")
    frappe.db.commit()


def assign_all_case_numbers():
    """One-time: every existing Opportunity gets its case number."""
    for name in frappe.get_all("Opportunity", filters={"custom_case_no": ["is", "not set"]},
                               pluck="name", order_by="creation asc", limit=0):
        _safe(ensure_trade_file, name)
    frappe.db.commit()


# ------------------------------------------------------------ user actions
def _writable(opportunity):
    doc = frappe.get_doc("Opportunity", opportunity)
    if not frappe.has_permission("Opportunity", "write", doc=doc):
        frappe.throw("Not permitted", frappe.PermissionError)
    return doc


@frappe.whitelist()
def set_case_exit(opportunity, exit_status, reason):
    if exit_status not in MANUAL_EXITS:
        frappe.throw("Choose Lost, Dropped / No Bid or On Hold.")
    if not (reason or "").strip():
        frappe.throw("A reason is required.")
    doc = _writable(opportunity)
    rank, _ = decide(collect_facts(doc))
    doc.db_set({"custom_case_exit": exit_status, "custom_case_exit_rank": rank,
                "custom_case_reason": reason.strip()[:1000]}, update_modified=True)
    return recompute(opportunity, source=("Opportunity", opportunity), note=reason)


@frappe.whitelist()
def set_case_stage(opportunity, stage, reason):
    """Record a stage that happened outside ERPNext (offer emailed, order executed, goods
    delivered, invoice paid) with the evidence. The documents can still move it further."""
    if stage not in STAGES:
        frappe.throw("Choose a case stage.")
    if not (reason or "").strip():
        frappe.throw("Give the evidence (email date and what it says).")
    doc = _writable(opportunity)
    doc.db_set({"custom_case_floor": stage, "custom_case_exit": None, "custom_case_exit_rank": 0,
                "custom_case_reason": reason.strip()[:1000]}, update_modified=True)
    return recompute(opportunity, source=("Opportunity", opportunity), note=reason.strip()[:500])


@frappe.whitelist()
def reopen_case(opportunity, reason=None):
    doc = _writable(opportunity)
    doc.db_set({"custom_case_exit": None, "custom_case_exit_rank": 0}, update_modified=True)
    return recompute(opportunity, source=("Opportunity", opportunity), note=reason or "Reopened")


@frappe.whitelist()
def link_quotation(opportunity, quotation):
    """An offer already sent without its inquiry: attach the submitted Quotation to the
    Opportunity (same customer and company), carry the case number, set the inquiry to
    Quotation and recompute the case status."""
    opp = _writable(opportunity)
    qtn = frappe.get_doc("Quotation", quotation)
    if not frappe.has_permission("Quotation", "write", doc=qtn):
        frappe.throw("Not permitted", frappe.PermissionError)
    if qtn.docstatus == 2:
        frappe.throw(f"{qtn.name} is cancelled.")
    if qtn.get("opportunity") and qtn.opportunity != opp.name:
        frappe.throw(f"{qtn.name} already belongs to {qtn.opportunity}.")
    if qtn.party_name != opp.party_name or qtn.company != opp.company:
        frappe.throw(f"{qtn.name} is for {qtn.party_name} ({qtn.company}), "
                     f"the inquiry for {opp.party_name} ({opp.company}).")
    case_no = opp.get("custom_case_no") or ensure_trade_file(opp)
    qtn.db_set("opportunity", opp.name, update_modified=False)
    meta = frappe.get_meta("Quotation")
    if meta.has_field(DIM_FIELD) and not qtn.get(DIM_FIELD):
        qtn.db_set(DIM_FIELD, case_no, update_modified=False)
    if frappe.get_meta("Quotation Item").has_field(DIM_FIELD):
        frappe.db.sql(f"update `tabQuotation Item` set `{DIM_FIELD}`=%s where parent=%s "
                      f"and ifnull(`{DIM_FIELD}`, '')=''", (case_no, qtn.name))
    if qtn.docstatus == 1 and opp.status not in ("Converted", "Closed", "Lost"):
        opp.db_set("status", "Quotation", update_modified=True)
    opp.add_comment("Comment", f"Quotation {qtn.name} linked to this inquiry.")
    return recompute(opp.name, source=("Quotation", qtn.name), note=f"Linked {qtn.name}")


@frappe.whitelist()
def create_case_number(opportunity):
    return ensure_trade_file(_writable(opportunity))


@frappe.whitelist()
def case_summary(opportunity):
    doc = frappe.get_doc("Opportunity", opportunity)
    if not frappe.has_permission("Opportunity", "read", doc=doc):
        frappe.throw("Not permitted", frappe.PermissionError)
    status = doc.get("custom_case_status") or "New Inquiry"
    rank = rank_of(status) or decide(collect_facts(doc))[0]
    return {"status": status, "rank": rank, "stages": STAGES,
            "exit": doc.get("custom_case_exit"), "since": doc.get("custom_case_status_since"),
            "case_no": doc.get("custom_case_no"), "reason": doc.get("custom_case_reason"),
            "known": status in ALL_STATUSES}


CASE_FIELDS = ("custom_case_no", "custom_case_status", "custom_case_status_since",
               "custom_case_reason", "custom_case_exit", "custom_case_exit_rank", "custom_case_floor")


def drop_history_links(doc, method=None):
    """on_trash (Sales Invoice, Delivery Note, Payment Entry ...): a case-history
    row only records that the document once moved the case on; it must not stop
    a cancelled document from being deleted. The status row stays, its link goes."""
    frappe.db.sql("update `tab%s` set source_doctype=NULL, source_name=NULL "
                  "where source_doctype=%%s and source_name=%%s" % LOG_DOCTYPE, (doc.doctype, doc.name))


def protect_case_fields(doc, method=None):
    """before_validate: the server owns the case fields and history.

    A form opened before a status change would otherwise save the old status
    back and drop history rows added since it was loaded.
    """
    if doc.is_new() or not frappe.get_meta("Opportunity").has_field("custom_case_history"):
        return
    stored = frappe.db.get_value("Opportunity", doc.name, list(CASE_FIELDS), as_dict=True) or {}
    for field in CASE_FIELDS:
        doc.set(field, stored.get(field))
    rows = frappe.get_all(LOG_DOCTYPE, filters={"parent": doc.name, "parenttype": "Opportunity"},
                          fields=["name", "status", "changed_on", "changed_by", "source_doctype",
                                  "source_name", "note", "idx"], order_by="idx asc")
    doc.set("custom_case_history", [])
    for row in rows:
        doc.append("custom_case_history", row)


# Customer documents that show their case's customer conversation. Add a
# doctype here (and its tab in setup.CASE_CONVERSATION_DOCTYPES) to extend it.
SEND_PRINT_FORMATS = {"Quotation": "IPSOL Quotation", "Sales Order": "IPSOL Proforma Invoice",
                      "Shipment File": "IPSOL Packing List", "Purchase Order": "IPSOL NIKEON Purchase Order"}
SEND_TITLES = {"Quotation": "Quotation", "Sales Order": "Proforma Invoice", "Delivery Note": "Delivery Note",
               "Sales Invoice": "Invoice", "Letter of Credit": "Letter of Credit",
               "CAD Collection": "CAD Collection", "Advance Payment": "Advance Payment",
               "Shipment File": "Packing List", "Purchase Order": "Purchase Order"}


@frappe.whitelist()
def case_opportunity(doctype, name):
    doc = frappe.get_doc(doctype, name)
    if not frappe.has_permission(doctype, "read", doc=doc):
        frappe.throw("Not permitted", frappe.PermissionError)
    return opportunity_for(doc)


@frappe.whitelist()
def document_pdf(doctype, name):
    """The submitted document as a PDF on its company letter head, attached to
    the document, for sending from the case conversation."""
    from ipsol_comms.services.quotation import company_letter_head, quotation_number

    doc = frappe.get_doc(doctype, name)
    if not frappe.has_permission(doctype, "read", doc=doc):
        frappe.throw("Not permitted", frappe.PermissionError)
    if doc.meta.is_submittable and doc.docstatus != 1:
        frappe.throw(f"Submit the {SEND_TITLES.get(doctype, doctype)} before sending it.")
    raw = (doc.get("custom_pi_no") if doctype == "Sales Order" else doc.get("custom_ci_no") or doc.name
           if doctype == "Sales Invoice" else doc.get("pl_no") or doc.name if doctype == "Shipment File" else doc.name)
    if doctype == "Sales Order" and not raw:
        frappe.throw("The Proforma Invoice number is given when the Sales Order is submitted.")
    number = quotation_number(raw)
    file_name = f"{number}.pdf".replace("/", "-")
    existing = frappe.get_all("File", filters={"attached_to_doctype": doctype, "attached_to_name": name,
                                               "file_name": file_name}, pluck="name", limit=1)
    result = {"file_name": file_name, "number": number, "title": SEND_TITLES.get(doctype, doctype),
              "opportunity": opportunity_for(doc)}
    if existing:
        return dict(result, name=existing[0])
    print_format = SEND_PRINT_FORMATS.get(doctype) or doc.meta.default_print_format or None
    if doctype == "Sales Invoice" and doc.get("custom_ci_no") and frappe.db.exists("Print Format",
                                                                                     "IPSOL Commercial Invoice"):
        print_format = "IPSOL Commercial Invoice"   # export invoice; local FBR invoices keep their format
    pdf = frappe.get_print(doctype, name, print_format=print_format, doc=doc, as_pdf=True,
                           letterhead=company_letter_head(doc.company) if doc.get("company") else None)
    file = frappe.get_doc({"doctype": "File", "file_name": file_name, "attached_to_doctype": doctype,
                           "attached_to_name": name, "is_private": 1, "content": pdf})
    file.insert(ignore_permissions=True)
    return dict(result, name=file.name)
