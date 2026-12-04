"""Event-driven team counters with a bounded, rotating reconciliation job."""
import frappe
from frappe.utils import cint
from ipsol_rfq_manager.conversation_policy import DOCUMENT_TYPES, scope_key


def enabled():
    return cint(frappe.conf.get("ipsol_v13_customer_counters")) or cint(frappe.conf.get("ipsol_customer_conversation_app"))


def _write(doctype, name, counts, supplier_unread=None):
    values = {"custom_unread_emails": counts["unread"], "custom_emails_today": counts["today"], "custom_last_email_received": counts["last_received"]}
    if supplier_unread is not None:
        values["custom_supplier_unread"] = supplier_unread
    meta = frappe.get_meta(doctype)
    values = {key: value for key, value in values.items() if meta.has_field(key)}
    if values and frappe.db.exists(doctype, name):
        frappe.db.set_value(doctype, name, values, update_modified=False)
        frappe.publish_realtime("ipsol_conversation_changed", {"doctype": doctype, "name": name}, doctype=doctype, docname=name, after_commit=True)


def sync_document(doctype, name):
    if doctype not in DOCUMENT_TYPES or not frappe.db.exists(doctype, name):
        return
    from ipsol_rfq_manager.unified_conversations import context, _all_headers, _counts
    if doctype == "Request for Quotation":
        from ipsol_rfq_manager.unified_conversations import supplier_tiles
        tiles = supplier_tiles(name)
        counts = {"unread": sum(row["counts"]["unread"] for row in tiles), "today": sum(row["counts"]["today"] for row in tiles), "last_received": max((row["counts"]["last_received"] for row in tiles if row["counts"]["last_received"]), default=None)}
        _write(doctype, name, counts, counts["unread"])
        return
    ctx = context(doctype, name)
    counts = _counts(_all_headers(ctx), ctx["side"])
    supplier_unread = counts["unread"] if ctx["side"] == "supplier" else None
    if doctype in ("Opportunity", "Quotation"):
        opportunities = [n for dt, n in ctx["docs"] if dt == "Opportunity"]
        supplier_unread = _supplier_total(opportunities)
    _write(doctype, name, counts, supplier_unread)


def _supplier_total(opportunities):
    if not opportunities:
        return 0
    companies = {frappe.db.get_value("Opportunity", opportunity, "company") for opportunity in opportunities}
    companies.discard(None)
    if not companies:
        return 0
    rfqs = set()
    for field in frappe.get_meta("Request for Quotation").fields:
        if field.fieldtype == "Link" and field.options == "Opportunity":
            rfqs.update(frappe.get_all("Request for Quotation", filters={field.fieldname: ["in", opportunities], "company": ["in", list(companies)], "docstatus": ["<", 2]}, pluck="name", limit_page_length=0))
    unread_names = set()
    from ipsol_rfq_manager.unified_conversations import _supplier_tiles
    for rfq in sorted(rfqs):
        tiles = _supplier_tiles(rfq, include_message_ids=True)
        counts = {"unread": sum(row["counts"]["unread"] for row in tiles), "today": sum(row["counts"]["today"] for row in tiles), "last_received": max((row["counts"]["last_received"] for row in tiles if row["counts"]["last_received"]), default=None)}
        _write("Request for Quotation", rfq, counts, counts["unread"])
        for row in tiles:
            unread_names.update(row["unread_names"])
    # Supplier quotations may also be entered directly against an Opportunity.
    # Include their conversation chains without requiring a remembered RFQ.
    if frappe.get_meta("Supplier Quotation").has_field("opportunity"):
        linked_quotes = set(frappe.get_all("Supplier Quotation Item", filters={"request_for_quotation": ["in", list(rfqs)], "parenttype": "Supplier Quotation"}, pluck="parent", limit_page_length=0)) if rfqs else set()
        direct_quotes = frappe.get_all("Supplier Quotation", filters={"opportunity": ["in", opportunities], "company": ["in", list(companies)], "docstatus": ["<", 2]}, pluck="name", limit_page_length=0)
        from ipsol_rfq_manager.unified_conversations import context, _all_headers
        from ipsol_rfq_manager.conversation_policy import is_internal
        for quotation in set(direct_quotes) - linked_quotes:
            for mail in _all_headers(context("Supplier Quotation", quotation)):
                if mail.sent_or_received == "Received" and not is_internal(mail.sender) and not cint(mail.get("custom_rfq_read")):
                    unread_names.add(mail.name)
    return len(unread_names)


def sync_customer(opportunity):
    sync_document("Opportunity", opportunity)


def sync_supplier(opportunity):
    if not frappe.db.exists("Opportunity", opportunity):
        return
    total = _supplier_total([opportunity])
    for dt, names in (("Opportunity", [opportunity]), ("Quotation", frappe.get_all("Quotation", filters={"opportunity": opportunity}, pluck="name", limit_page_length=0))):
        if frappe.get_meta(dt).has_field("custom_supplier_unread"):
            for name in names:
                frappe.db.set_value(dt, name, "custom_supplier_unread", total, update_modified=False)


def queue_context(doctype, name, supplier=None):
    if not enabled() or doctype not in DOCUMENT_TYPES or not name:
        return
    frappe.enqueue("ipsol_rfq_manager.customer_counters.reconcile_context", doctype=doctype, name=name, supplier=supplier, enqueue_after_commit=True, job_id="ipsol-counter-" + scope_key(doctype, name, supplier), deduplicate=True)


def reconcile_context(doctype, name, supplier=None):
    # Run background reconciliation in the scheduler's trusted context; caller
    # supplied names are not exposed back to the request that enqueued the job.
    previous = frappe.session.user
    try:
        frappe.set_user("Administrator")
        from ipsol_rfq_manager.unified_conversations import context
        targets = {(doctype, name)}
        opportunities = set()
        if frappe.db.exists(doctype, name):
            doc = frappe.get_doc(doctype, name)
            suppliers = ([supplier] if supplier else []) if doctype == "Request for Quotation" else [doc.get("supplier")]
            related_docs = [doc]
            for supplier in suppliers:
                ctx = context(doctype, name, supplier)
                targets.update(ctx["docs"])
                related_docs.extend(ctx["docs"].values())
            for related in related_docs:
                for field in related.meta.fields:
                    if field.fieldtype == "Link" and field.options == "Opportunity" and related.get(field.fieldname):
                        opportunities.add(related.get(field.fieldname))
        for target_dt, target_name in sorted(targets):
            sync_document(target_dt, target_name)
        for opportunity in opportunities:
            sync_supplier(opportunity)

    finally:
        frappe.set_user(previous)


def communication_changed(doc, method=None):
    if not enabled() or doc.get("communication_medium") != "Email":
        return
    if method != "on_trash" and doc.sent_or_received == "Received" and doc.reference_doctype not in set(DOCUMENT_TYPES) - {"Lead"} and not doc.get("custom_deal_opportunity"):
        frappe.enqueue("ipsol_rfq_manager.unified_conversations.auto_link_reference", communication=doc.name, enqueue_after_commit=True, job_id="ipsol-mail-match-" + doc.name, deduplicate=True)
    contexts = set()
    previous = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    for record in (doc, previous):
        if not record:
            continue
        if record.get("reference_doctype") in DOCUMENT_TYPES and record.get("reference_name"):
            contexts.add((record.reference_doctype, record.reference_name, record.get("custom_rfq_supplier")))
        if record.get("custom_deal_opportunity"):
            contexts.add(("Opportunity", record.custom_deal_opportunity, None))
    if frappe.db.exists("DocType", "IPSOL Conversation Link"):
        for row in frappe.get_all("IPSOL Conversation Link", filters={"communication": doc.name}, fields=["reference_doctype", "reference_name", "supplier"], limit_page_length=0):
            contexts.add((row.reference_doctype, row.reference_name, row.supplier))
    for doctype, name, supplier in contexts:
        queue_context(doctype, name, supplier)


def document_changed(doc, method=None):
    if enabled() and not doc.is_new():
        queue_context(doc.doctype, doc.name, doc.get("supplier"))


def reconcile():
    """Scan every document over time, including old deals and zero-count resets.

    Each run processes at most 100 records per type. A stable name cursor avoids
    starving old records when recently modified work keeps arriving.
    """
    if not enabled():
        return
    cache = frappe.cache
    for doctype in DOCUMENT_TYPES:
        key = "ipsol_conversation_reconcile:" + doctype
        cursor = cache.get_value(key) or ""
        names = frappe.get_all(doctype, filters={"name": [">", cursor]}, pluck="name", order_by="name asc", limit_page_length=100)
        for name in names:
            frappe.enqueue("ipsol_rfq_manager.customer_counters.reconcile_context", doctype=doctype, name=name, job_id="ipsol-counter-" + scope_key(doctype, name), deduplicate=True)
        cache.set_value(key, names[-1] if len(names) == 100 else "")
    backfill_reference_links()


def backfill_reference_links():
    """Gradually migrate old unmatched emails after the new interface is enabled."""
    if not cint(frappe.conf.get("ipsol_customer_conversation_app")):
        return
    cache = frappe.cache
    if cache.get_value("ipsol_reference_backfill_complete"):
        return
    cursor = cache.get_value("ipsol_reference_backfill_cursor") or ""
    rows = frappe.get_all("Communication", filters={"name": [">", cursor], "communication_medium": "Email", "sent_or_received": "Received", "custom_deal_opportunity": ["is", "not set"]}, fields=["name", "reference_doctype"], order_by="name asc", limit_page_length=100)
    for row in rows:
        if row.reference_doctype not in set(DOCUMENT_TYPES) - {"Lead"}:
            frappe.enqueue("ipsol_rfq_manager.unified_conversations.auto_link_reference", communication=row.name, job_id="ipsol-mail-match-" + row.name, deduplicate=True)
    cache.set_value("ipsol_reference_backfill_cursor", rows[-1].name if rows else cursor)
    if len(rows) < 100:
        cache.set_value("ipsol_reference_backfill_complete", True)


def preserve_counters(doc, method=None):
    """Saving an old form must not overwrite newer background counter values."""
    fields = [field for field in ("custom_unread_emails", "custom_emails_today", "custom_supplier_unread", "custom_last_email_received") if doc.meta.has_field(field)]
    if not fields:
        return
    previous = doc.get_doc_before_save()
    if previous:
        for field in fields:
            doc.set(field, previous.get(field))
    elif doc.is_new():
        for field in fields:
            doc.set(field, None if field == "custom_last_email_received" else 0)
