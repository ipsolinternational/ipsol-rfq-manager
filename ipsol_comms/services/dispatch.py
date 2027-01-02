"""Portal-free RFQ dispatch, shared app quota and zero-reply reminders.

Limits apply to *app-controlled queue submissions*, not all native ERPNext mail.
An SMTP 'Sent' event means accepted by the outgoing SMTP server; it does not
prove recipient delivery. Never send a duplicate when Email Queue state is unclear.
"""

import json
import re

import frappe
from frappe.utils import add_days, add_to_date, now_datetime, validate_email_address
from frappe.utils.html_utils import sanitize_html
from frappe.core.doctype.communication.email import make

from ipsol_comms.services.common import addr_list, email_company, is_internal, key_for, resolve_sender, safe_scope, required_company_rfq_sender, default_rfq_account
from ipsol_comms.services.policy import allow_attempt, domain_of, reminder_due, reminder_window_open, permanent_smtp_reject
from ipsol_comms.services.matching import ensure_link


def settings():
    return frappe.get_single("IPSOL Comms Settings")


def _sender_for_rfq(doc):
    """Use the verified IPSOL or NIKEON procurement mailbox for every RFQ."""
    required = required_company_rfq_sender(doc.company)
    account = doc.get("custom_ipsol_sender_account")
    if required:
        valid_account = default_rfq_account(doc.company)  # validates enabled + mapped
        if account != valid_account:
            # Each company has exactly one allowed procurement mailbox, so a stale
            # choice (company changed, RFQ copied) is corrected instead of blocking.
            doc.custom_ipsol_sender_account = valid_account
            if doc.name and not doc.is_new():
                frappe.db.set_value("Request for Quotation", doc.name, "custom_ipsol_sender_account",
                                    valid_account, update_modified=False)
        return required
    if not account:
        frappe.throw("Set RFQ Outgoing Email Account before submitting a supplier RFQ.")
    email = frappe.db.get_value("Email Account", account, "email_id")
    if not email:
        frappe.throw("Selected RFQ Email Account has no email address.")
    resolve_sender(doc.company, email)
    return email.lower()


# Each company's RFQ email template (company abbreviation -> Email Template).
RFQ_TEMPLATES = {"IPSOL": "IPSOL - Supplier RFQ", "NGT": "NIKEON - Supplier RFQ"}


def rfq_template(company):
    """The company's own RFQ email template, if it exists."""
    if not company:
        return None
    abbr = frappe.get_cached_value("Company", company, "abbr")
    name = RFQ_TEMPLATES.get(abbr)
    if not name:
        first = (company.split() or [""])[0]
        name = frappe.db.get_value("Email Template", {"name": ["like", f"{first}%Supplier RFQ%"]}, "name")
    return name if name and frappe.db.exists("Email Template", name) else None


def set_company_template(doc):
    """Fill the company's RFQ template (and its text when the message is empty);
    replace another company's template left on a copied RFQ."""
    template = rfq_template(doc.company)
    if not template or not doc.meta.has_field("email_template"):
        return
    current = doc.get("email_template")
    if current == template:
        return
    if current and current not in RFQ_TEMPLATES.values():
        return   # someone picked a different template on purpose
    doc.email_template = template
    tpl = frappe.get_doc("Email Template", template)
    body = tpl.response_html if tpl.get("use_html") else tpl.response
    if not current and not (doc.get("message_for_supplier") or "").strip() or current:
        if doc.meta.has_field("use_html") and tpl.get("use_html"):
            doc.use_html = 1
            doc.mfs_html = body
        doc.message_for_supplier = body
        if tpl.subject and doc.meta.has_field("subject"):
            doc.subject = tpl.subject


def one_rfq_per_supplier(doc, method=None):
    """RFQ validate (owner rule): one RFQ tile per supplier per case. A supplier already on
    another draft or submitted RFQ of the same Opportunity cannot be added to a new one -
    revisions and questions go as replies in that supplier's existing RFQ thread."""
    opportunity = doc.get("opportunity")
    if not opportunity or doc.docstatus == 2:
        return
    from ipsol_comms.services.policy import suppliers_already_on_case
    others = frappe.get_all("Request for Quotation", filters={"opportunity": opportunity,
        "name": ["!=", doc.name], "docstatus": ["<", 2]}, pluck="name")
    if not others:
        return
    rows = frappe.get_all("Request for Quotation Supplier", filters={"parenttype": "Request for Quotation",
        "parent": ["in", others]}, fields=["parent", "supplier"], order_by="creation asc", limit_page_length=0)
    found = suppliers_already_on_case([r.supplier for r in doc.suppliers], [(r.parent, r.supplier) for r in rows])
    if found:
        listed = ", ".join(f"{s} ({r})" for s, r in list(found.items())[:10])
        more = f" and {len(found) - 10} more" if len(found) > 10 else ""
        frappe.throw("One RFQ per supplier per case: already on an RFQ of " + opportunity + ": "
                     + listed + more + ". Remove them from this RFQ and send the change as a reply "
                     "in their existing RFQ thread.", title="Supplier already has an RFQ for this case")


def set_company_sender(doc, method=None):
    """RFQ validate: always use the company's own procurement mailbox and RFQ template."""
    if doc.docstatus == 0:
        try:
            set_company_template(doc)
        except Exception:
            frappe.log_error(title="RFQ: company email template not applied")
    if doc.docstatus != 0 or not required_company_rfq_sender(doc.company):
        return
    try:
        account = default_rfq_account(doc.company)
    except Exception:
        return  # a missing/disabled mailbox is reported clearly on submit
    if account and doc.get("custom_ipsol_sender_account") != account:
        doc.custom_ipsol_sender_account = account


@frappe.whitelist()
def default_sender_account(company):
    """Provide the RFQ form with the company's authorized procurement account."""
    if not company or not frappe.has_permission("Company", doc=company, ptype="read"):
        frappe.throw("Company access required", frappe.PermissionError)
    name = default_rfq_account(company)
    template = rfq_template(company)
    if not name:
        return {"account": None, "email": None, "template": template}
    return {"account": name, "email": required_company_rfq_sender(company), "template": template}


def _render_subject_template(doc, text):
    """Fill {{ field }} placeholders an RFQ subject may carry (ERPNext email
    templates use them); never leave raw template code in a supplier's subject."""
    if "{{" not in text and "{%" not in text:
        return text
    context = {k: v for k, v in doc.as_dict().items()
               if isinstance(v, (str, int, float)) or v is None}
    try:
        text = frappe.render_template(text, context, restrict_globals=True)
    except Exception:
        text = re.sub(r"\{\{.*?\}\}|\{%.*?%\}", "", text)
    return re.sub(r"\s+", " ", text).strip(" -–|")


def _rfq_subject(doc):
    ref = str(doc.get("custom_internal_rfq_no") or doc.name)
    subject = str(doc.get("subject") or "Request for Quotation").strip()
    subject = _render_subject_template(doc, subject) or "Request for Quotation"
    if ref.lower() not in subject.lower():
        subject = f"RFQ #{ref} - {subject}"
    return subject[:240]


def _body_html(doc, supplier):
    content = (doc.get("mfs_html") if doc.get("use_html") else doc.get("message_for_supplier")) or ""
    # Whitelist template context: do not expose other suppliers, internal notes,
    # or procurement contacts to a recipient's Jinja email template.
    args = {
        "name": doc.name, "company": doc.company,
        "transaction_date": doc.transaction_date,
        "items": [{"item_code": row.item_code, "item_name": row.item_name,
                   "description": row.description, "qty": row.qty, "uom": row.uom}
                  for row in doc.items],
        "supplier": supplier.supplier,
        "supplier_name": supplier.supplier_name,
    }
    # The RFQ template must not use portal links / password variables.
    args["portal_link"] = ""
    args["update_password_link"] = ""
    rendered = frappe.render_template(content, args, restrict_globals=True)
    return sanitize_html(rendered)


def _attach_list(doc, supplier=None):
    attachments = []
    if doc.get("send_attached_files"):
        files = frappe.get_all("File", filters={"attached_to_doctype": "Request for Quotation",
            "attached_to_name": doc.name}, pluck="name", limit_page_length=100)
        attachments.extend(files)
    if doc.get("send_document_print"):
        # Match ERPNext's supplier-specific print view; do not persist .vendor change.
        document = frappe.get_doc("Request for Quotation", doc.name)
        document.vendor = supplier.supplier if supplier else None
        try:
            attachments.append(frappe.attach_print("Request for Quotation", document.name,
                doc=document, print_format=document.meta.default_print_format or "Standard"))
        except Exception:
            frappe.log_error("IPSOL RFQ: supplier-specific print failed", frappe.get_traceback())
            raise
    return attachments


def _new_delivery(*, source, reference_doctype, reference_name, company, supplier, stage, sender,
                  to, subject, html, reply_to=None, cc=None):
    key = key_for("ipsol-comms", reference_doctype, reference_name, supplier, stage,
                  "" if stage != "Direct" else frappe.generate_hash(length=20))
    if frappe.db.exists("IPSOL Email Delivery", key):
        return frappe.get_doc("IPSOL Email Delivery", key)
    doc = frappe.get_doc({
        "doctype": "IPSOL Email Delivery", "unique_key": key,
        "reference_doctype": reference_doctype, "reference_name": reference_name,
        "rfq": source or None, "company": company, "supplier": supplier or None, "stage": stage,
        "from_email": sender, "to_email": to, "cc": cc or "",
        "recipient_count": len(set(addr_list(to) + addr_list(cc))), "subject": subject,
        "body_html": html, "reply_to_communication": reply_to or None,
        "state": "Pending", "attempt_count": 0,
    })
    doc.insert(ignore_permissions=True)
    return doc


def queue_rfq(rfq):
    """Called inside RFQ on_submit; no native supplier portal sending is invoked."""
    doc = frappe.get_doc("Request for Quotation", rfq)
    if doc.docstatus != 1:
        frappe.throw("Submit the RFQ before sending.")
    recipients = [row for row in doc.suppliers if row.send_email and row.email_id]
    if not recipients:
        return 0
    sender = _sender_for_rfq(doc)  # fail submit rather than silently use wrong account
    frappe.db.set_value("Request for Quotation", doc.name, "custom_ipsol_supplier_total", len(doc.suppliers), update_modified=False)
    seen = set()
    created = 0
    for row in recipients:
        if row.supplier in seen:
            frappe.throw("Supplier selected more than once on RFQ: " + row.supplier)
        seen.add(row.supplier)
        supplier = frappe.get_doc("Supplier", row.supplier)
        if supplier.disabled or supplier.get("custom_ipsol_do_not_contact") or supplier.get("custom_ipsol_verification") == "Blocked":
            frappe.throw("Blocked supplier on RFQ: " + row.supplier)
        if supplier.get("custom_ipsol_email_health") == "Permanent Reject":
            frappe.throw("Supplier email permanently rejected: " + row.supplier)
        dest = (row.email_id or "").strip().lower()
        validate_email_address(dest, throw=True)
        email = _new_delivery(source=doc.name, reference_doctype=doc.doctype,
            reference_name=doc.name, company=doc.company, supplier=row.supplier,
            stage="Initial", sender=sender, to=dest,
            subject=_rfq_subject(doc), html=_body_html(doc, row))
        if email.state == "Pending":
            created += 1
    frappe.enqueue("ipsol_comms.services.dispatch.process_queue", queue="long", enqueue_after_commit=True)
    return created


@frappe.whitelist(methods=["POST"])
def retry_initial(rfq):
    doc = safe_scope("Request for Quotation", rfq, "write")
    if doc.docstatus != 1:
        frappe.throw("Only submitted RFQs can be queued.")
    return {"new": queue_rfq(rfq)}


@frappe.whitelist(methods=["POST"])
def prioritize_rfq(rfq):
    """Move this RFQ's Pending invitations to the front of the bulk queue.

    The queue drains oldest-first by creation; quotas and every send check stay
    unchanged. Only Pending rows of this one RFQ are touched; nothing is sent here.
    """
    doc = safe_scope("Request for Quotation", rfq, "write")
    if doc.docstatus != 1:
        frappe.throw("Only submitted RFQs can be prioritised.")
    oldest = frappe.db.sql("SELECT MIN(creation) FROM `tabIPSOL Email Delivery` WHERE state='Pending'")[0][0]
    names = frappe.get_all("IPSOL Email Delivery", filters={"rfq": rfq, "state": "Pending"},
        pluck="name", order_by="creation asc", limit_page_length=0)
    if not names or not oldest:
        return {"moved": 0}
    front = add_to_date(oldest, seconds=-(len(names) + 1))
    for i, name in enumerate(names):
        frappe.db.set_value("IPSOL Email Delivery", name, "creation",
                            add_to_date(front, seconds=i), update_modified=False)
    frappe.enqueue("ipsol_comms.services.dispatch.process_queue", queue="long", enqueue_after_commit=True)
    return {"moved": len(names)}


@frappe.whitelist(methods=["POST"])
def resend_supplier_emails(rfq_name):
    # Signature matches ERPNext's native POST action exactly.
    return retry_initial(rfq_name)


def _domain(email):
    return (email or "").lower().rsplit("@", 1)[-1]


def _quota_available(delivery, conf):
    # Serialize reservation across all workers; prevents simultaneous dispatch
    # workers exceeding quotas by racing on aggregate count.
    frappe.db.sql("SELECT name FROM `tabDocType` WHERE name='IPSOL Email Delivery' FOR UPDATE")
    hour_ago = add_to_date(now_datetime(), hours=-1)
    active = ["Queued", "Sent", "Error", "Rejected"]
    rows = frappe.get_all("IPSOL Email Delivery", filters={"reserved_at": [">=", hour_ago],
        "state": ["in", active]}, fields=["from_email", "stage", "recipient_count"], limit_page_length=0)
    return allow_attempt([(x.from_email, x.stage, x.recipient_count or 1) for x in rows],
                         delivery.from_email, delivery.stage,
                         int(conf.domain_hourly_limit or 60),
                         int(conf.rfq_hourly_limit or 120),
                         delivery.recipient_count or 1)


def _has_supplier_reply(rfq, supplier, email=None, since=None):
    # A single matched incoming supplier email is enough to stop both reminders.
    links = frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": "Request for Quotation",
        "scope_name": rfq, "supplier": supplier, "state": "Included"},
        pluck="communication", limit_page_length=0)
    if links:
        rows = frappe.get_all("Communication", filters={"name": ["in", links],
            "sent_or_received": "Received", "communication_medium": "Email"},
            fields=["name", "sender"], limit_page_length=0)
        if any(not is_internal(row.sender) for row in rows):
            return True
    # Safety net: an unlinked email from the exact selected sender address may be a
    # reply in a broken thread. Hold reminder for review rather than risk emailing.
    if email and since:
        candidates = frappe.get_all("Communication", filters={"sender": email,
            "sent_or_received": "Received", "creation": [">=", since]},
            fields=["name", "email_account"], limit_page_length=25)
        company = frappe.db.get_value("Request for Quotation", rfq, "company")
        if any(email_company(row) == company for row in candidates):
            return True
    return False


def _may_send(delivery):
    if delivery.stage == "Direct":
        return True
    if not delivery.rfq or frappe.db.get_value("Request for Quotation", delivery.rfq, "docstatus") != 1:
        return False
    row = frappe.get_all("Request for Quotation Supplier", filters={"parent": delivery.rfq,
        "parenttype": "Request for Quotation", "supplier": delivery.supplier},
        fields=["custom_ipsol_hold_reminders", "custom_ipsol_response_status"], limit_page_length=1)
    if not row:
        return False
    master = frappe.get_doc("Supplier", delivery.supplier)
    if master.disabled or master.get("custom_ipsol_do_not_contact") or master.get("custom_ipsol_email_health") == "Permanent Reject":
        return False
    if delivery.stage != "Initial":
        # Owner policy: reminders depend on ZERO actual supplier replies, not a
        # manually edited response-status label. Explicit holds still stop them.
        initial = frappe.get_all("IPSOL Email Delivery", filters={"rfq": delivery.rfq,
            "supplier": delivery.supplier, "stage": "Initial", "state": "Sent"},
            fields=["sent_at", "to_email"], limit_page_length=1)
        if not initial or not initial[0].sent_at or row[0].custom_ipsol_hold_reminders:
            return False
        if _has_supplier_reply(delivery.rfq, delivery.supplier, initial[0].to_email, initial[0].sent_at):
            return False
    return True


def _send_one(delivery, conf):
    if not _may_send(delivery):
        delivery.db_set("state", "Cancelled")
        return
    if not _quota_available(delivery, conf):
        return
    # The global quota lock serializes workers. Re-read the record *after* the
    # lock; a different worker may already have queued this exact recipient.
    current = frappe.db.sql("SELECT state FROM `tabIPSOL Email Delivery` WHERE name=%s FOR UPDATE",
                            delivery.name, as_dict=True)
    if not current or current[0].state != "Pending":
        return
    resolve_sender(delivery.company, delivery.from_email)
    sender = delivery.from_email
    attachment_names = []
    if delivery.rfq:
        rfq = frappe.get_doc("Request for Quotation", delivery.rfq)
        required = required_company_rfq_sender(rfq.company)
        if delivery.company != rfq.company or (required and sender.strip().lower() != required):
            frappe.throw("Queued sender does not match the RFQ company's procurement mailbox")
        row = next((r for r in rfq.suppliers if r.supplier == delivery.supplier), None)
        if delivery.stage == "Initial" and row:
            attachment_names = _attach_list(rfq, row)
    if delivery.attachments_json:
        attachment_names.extend(frappe.parse_json(delivery.attachments_json) or [])
    # Owner rule: every supplier email (RFQ and reminders) carries the sending
    # mailbox's saved signature, added after sanitizing so its design is kept.
    from ipsol_comms.services.policy import ensure_signed
    signature = frappe.db.get_value("Email Account", {"email_id": (sender or "").strip()}, "signature") or ""
    content = ensure_signed(sanitize_html(delivery.body_html or ""), signature)
    result = make(doctype=delivery.reference_doctype, name=delivery.reference_name,
        content=content, subject=delivery.subject,
        sender=sender, recipients=delivery.to_email, cc=delivery.cc or None,
        attachments=attachment_names or None, send_email=True, now=False,
        in_reply_to=delivery.reply_to_communication or None,
        raw_html=True, add_css=False)
    name = result.get("name")
    if not name:
        frappe.throw("Email API did not return a Communication ID")
    queue_id = frappe.db.get_value("Email Queue", {"communication": name}, "name")
    delivery.db_set({"communication": name, "email_queue": queue_id,
        "reserved_at": now_datetime(), "state": "Queued", "attempt_count": delivery.attempt_count + 1})
    if delivery.rfq:
        ensure_link(name, "Request for Quotation", delivery.rfq, delivery.company,
                    delivery.supplier, "app RFQ email / reminder", "Included", False, received=False)
    elif delivery.reference_doctype == "Opportunity":
        ensure_link(name, "Opportunity", delivery.reference_name, delivery.company,
                    reason="app customer reply", state="Included", internal=False, received=False)
    elif delivery.reference_doctype == "Purchase Order":
        ensure_link(name, "Purchase Order", delivery.reference_name, delivery.company,
                    reason="sent from the purchase order", state="Included", internal=False, received=False)
    elif delivery.reference_doctype == "Task":
        ensure_link(name, "Task", delivery.reference_name, delivery.company,
                    reason="sent from the project", state="Included", internal=False, received=False)
        from ipsol_comms.services.project_conversations import update_status
        update_status(delivery.reference_name)


def process_queue():
    conf = settings()
    if not conf.dispatch_enabled:
        return {"paused": True}
    # Priority queue: ordinary conversations must not be trapped behind 500
    # pending bulk RFQ invitations when an outgoing quota is exhausted.
    pending = frappe.get_all("IPSOL Email Delivery", filters={"state": "Pending", "stage": "Direct"},
        fields=["name"], order_by="creation asc", limit_page_length=100)
    pending += frappe.get_all("IPSOL Email Delivery", filters={"state": "Pending", "stage": ["!=", "Direct"]},
        fields=["name"], order_by="creation asc", limit_page_length=150)
    processed = 0
    for row in pending:
        # Each scheduler invocation has its own transaction. A queued email and its
        # reservation must commit together. Errors are recorded without retrying.
        doc = frappe.get_doc("IPSOL Email Delivery", row.name)
        if doc.state != "Pending":
            continue
        try:
            _send_one(doc, conf)
            # db_set mutates doc.state in Frappe, but rely on persisted state
            # to make this counter correct even if a hook changes it.
            if frappe.db.get_value("IPSOL Email Delivery", row.name, "state") == "Queued":
                processed += 1
            frappe.db.commit()
        except Exception:
            frappe.db.rollback()
            frappe.log_error("IPSOL Comms dispatch failure", frappe.get_traceback())
            frappe.db.set_value("IPSOL Email Delivery", row.name, {"state": "Error",
                "last_error": "Queue operation failed; review Error Log before retrying"})
            frappe.db.commit()
    return {"queued": processed}


def reconcile_email_queue():
    rows = frappe.get_all("IPSOL Email Delivery", filters={"state": "Queued"},
        fields=["name", "communication", "email_queue", "stage", "supplier", "rfq"],
        limit_page_length=1000)
    for row in rows:
        qname = row.email_queue or frappe.db.get_value("Email Queue", {"communication": row.communication}, "name")
        if not qname:
            continue
        status = frappe.db.get_value("Email Queue", qname, "status")
        if status == "Sent":
            frappe.db.set_value("IPSOL Email Delivery", row.name,
                {"state": "Sent", "sent_at": now_datetime(), "email_queue": qname})
        elif status == "Error":
            error_text = frappe.db.get_value("Email Queue", qname, "error") or ""
            permanent = permanent_smtp_reject(error_text)
            frappe.db.set_value("IPSOL Email Delivery", row.name,
                {"state": "Rejected" if permanent else "Error", "email_queue": qname,
                 "last_error": "Permanent recipient rejection" if permanent else "Email Queue error; inspect SMTP response"})
            if permanent and row.supplier:
                # Permanently rejected addresses must never be selected by our
                # supplier picker or scheduled reminders again.
                frappe.db.set_value("Supplier", row.supplier, "custom_ipsol_email_health", "Permanent Reject")


def schedule_reminders():
    conf = settings()
    if not conf.reminders_enabled:
        return
    today = now_datetime()
    sent = frappe.get_all("IPSOL Email Delivery", filters={"stage": "Initial", "state": "Sent"},
        fields=["rfq", "supplier", "company", "from_email", "to_email", "sent_at", "communication"],
        limit_page_length=5000)
    for item in sent:
        if not item.sent_at or not item.rfq or not item.supplier:
            continue
        rfq = frappe.get_doc("Request for Quotation", item.rfq)
        if rfq.docstatus != 1:
            continue
        if not reminder_window_open(rfq.transaction_date, rfq.schedule_date, today):
            continue
        row = next((r for r in rfq.suppliers if r.supplier == item.supplier), None)
        if row is None or row.get("custom_ipsol_hold_reminders") or (
                row.get("custom_ipsol_response_status") or "Awaiting Reply") != "Awaiting Reply":
            continue
        if _has_supplier_reply(item.rfq, item.supplier, item.to_email, item.sent_at):
            continue
        due_stages = reminder_due(item.sent_at, today,
            int(conf.first_reminder_days or 3), int(conf.second_reminder_days or 7))
        for stage in due_stages:
            existing = frappe.get_all("IPSOL Email Delivery", filters={"rfq": item.rfq,
                "supplier": item.supplier, "stage": stage}, fields=["name"], limit_page_length=1)
            if existing:
                continue
            if stage == "Reminder 2":
                first = frappe.get_all("IPSOL Email Delivery", filters={"rfq": item.rfq,
                    "supplier": item.supplier, "stage": "Reminder 1", "state": "Sent"},
                    fields=["name"], limit_page_length=1)
                if not first:
                    continue
                sent1 = frappe.db.get_value("IPSOL Email Delivery", first[0].name, "sent_at")
                if not sent1 or today < add_days(sent1, 1):
                    continue
            reply_to = item.communication
            if stage == "Reminder 2":
                reply_to = frappe.db.get_value("IPSOL Email Delivery", first[0].name, "communication") or reply_to
            sender = _sender_for_rfq(rfq)
            _new_delivery(source=item.rfq, reference_doctype="Request for Quotation",
                reference_name=item.rfq, company=item.company, supplier=item.supplier,
                stage=stage, sender=sender, to=item.to_email,
                subject=_thread_subject(reply_to, rfq),
                html=_reminder_body(rfq, item.supplier, sender, reply_to), reply_to=reply_to)
    frappe.enqueue("ipsol_comms.services.dispatch.process_queue", queue="long", enqueue_after_commit=True)



def _reminder_template(rfq, salutation="Sir/Ma'am"):
    reference = str(rfq.get("custom_internal_rfq_no") or rfq.name)
    return ("<p>Dear " + frappe.utils.escape_html(salutation) + ",</p><p>We are following up on our RFQ "
            + frappe.utils.escape_html(reference)
            + " sent earlier (below). Please share your quotation or confirmation at your earliest convenience.</p>")


def _supplier_salutation(supplier):
    """Owner rule: 'Dear <last name>,' from the supplier's contact; Sir/Ma'am when no name."""
    contact = frappe.db.get_value("Supplier", supplier, "supplier_primary_contact")
    last = first = ""
    if contact:
        first, last = frappe.db.get_value("Contact", contact, ["first_name", "last_name"]) or ("", "")
    from ipsol_comms.services.policy import salutation_name
    return salutation_name(first, last)


def _thread_subject(reply_to, rfq):
    """Reminders keep the exact subject of the RFQ email they answer, so the supplier's
    mail program files them in the same conversation."""
    subject = frappe.db.get_value("Communication", reply_to, "subject") if reply_to else None
    subject = (subject or _rfq_subject(rfq)).strip()
    return subject if subject.lower().startswith("re:") else "Re: " + subject


def _reminder_body(rfq, supplier, sender, reply_to):
    """Reminder text + the mailbox signature + the full earlier thread quoted below."""
    return complete_email(_reminder_template(rfq, _supplier_salutation(supplier)), sender, reply_to)


@frappe.whitelist(methods=["POST"])
def queue_manual_reminders(rfq, supplier=None):
    """Queue at most one *next* reminder for each zero-reply invited supplier.

    Manual reminders consume the same two stages and hourly quotas as scheduled
    reminders. A pending/error stage is not silently retried. No email is sent
    by the request; background sending remains subject to dispatch_enabled.
    """
    doc = safe_scope("Request for Quotation", rfq, "write")
    if doc.docstatus != 1:
        frappe.throw("Submit the RFQ before sending supplier reminders.")
    if supplier and supplier not in {x.supplier for x in doc.suppliers}:
        frappe.throw("Supplier does not belong to this RFQ.")
    sender = _sender_for_rfq(doc)
    allowed = {x.supplier for x in doc.suppliers if x.supplier and x.send_email}
    suppliers = [supplier] if supplier else sorted(allowed)
    created, skipped = [], []
    for supplier_name in suppliers:
        if supplier_name not in allowed:
            skipped.append({"supplier": supplier_name, "reason": "RFQ email not enabled"})
            continue
        initial_rows = frappe.get_all("IPSOL Email Delivery", filters={
            "rfq": rfq, "supplier": supplier_name, "stage": "Initial", "state": "Sent"},
            fields=["to_email", "sent_at", "communication", "from_email"], limit_page_length=1)
        if not initial_rows or not initial_rows[0].sent_at:
            skipped.append({"supplier": supplier_name, "reason": "Initial RFQ email not confirmed sent"})
            continue
        initial = initial_rows[0]
        row = next(x for x in doc.suppliers if x.supplier == supplier_name)
        if row.get("custom_ipsol_hold_reminders"):
            skipped.append({"supplier": supplier_name, "reason": "Reminders manually held"})
            continue
        if _has_supplier_reply(rfq, supplier_name, initial.to_email, initial.sent_at):
            skipped.append({"supplier": supplier_name, "reason": "Supplier already replied"})
            continue
        master = frappe.get_doc("Supplier", supplier_name)
        if (master.disabled or master.get("custom_ipsol_do_not_contact") or
                master.get("custom_ipsol_email_health") == "Permanent Reject" or
                master.get("custom_ipsol_verification") == "Blocked"):
            skipped.append({"supplier": supplier_name, "reason": "Supplier blocked or email rejected"})
            continue
        prior = frappe.get_all("IPSOL Email Delivery", filters={
            "rfq": rfq, "supplier": supplier_name, "stage": ["in", ["Reminder 1", "Reminder 2"]]},
            fields=["stage", "state", "sent_at", "reserved_at"], limit_page_length=5)
        already = {x.stage: x for x in prior}
        if "Reminder 2" in already:
            skipped.append({"supplier": supplier_name, "reason": "Maximum two reminders reached or queued"})
            continue
        if "Reminder 1" not in already:
            stage, reply_to = "Reminder 1", initial.communication
        else:
            if already["Reminder 1"].state != "Sent":
                skipped.append({"supplier": supplier_name, "reason": "Previous reminder not sent successfully"})
                continue
            # Avoid accidental rapid-fire reminders even for manual actions.
            if already["Reminder 1"].sent_at and now_datetime() < add_days(already["Reminder 1"].sent_at, 1):
                skipped.append({"supplier": supplier_name, "reason": "Previous reminder sent within 24 hours"})
                continue
            previous = frappe.db.get_value("IPSOL Email Delivery", {
                "rfq": rfq, "supplier": supplier_name, "stage": "Reminder 1"}, "communication")
            stage, reply_to = "Reminder 2", previous or initial.communication
        new = _new_delivery(source=rfq, reference_doctype="Request for Quotation",
            reference_name=rfq, company=doc.company, supplier=supplier_name,
            stage=stage, sender=sender, to=initial.to_email,
            subject=_thread_subject(reply_to, doc),
            html=_reminder_body(doc, supplier_name, sender, reply_to), reply_to=reply_to)
        created.append({"supplier": supplier_name, "stage": stage, "delivery": new.name})
    if created:
        doc.add_comment("Comment", "Manual zero-reply reminders queued: " + str(len(created)))
        frappe.enqueue("ipsol_comms.services.dispatch.process_queue", queue="long", enqueue_after_commit=True)
    return {"queued": len(created), "created": created, "skipped": skipped,
            "sending_enabled": bool(settings().dispatch_enabled)}


@frappe.whitelist()
def dispatch_summary(rfq):
    safe_scope("Request for Quotation", rfq)
    rows = frappe.get_list("IPSOL Email Delivery", filters={"rfq": rfq},
        fields=["name", "supplier", "stage", "state", "sent_at", "to_email",
                "last_error", "reserved_at"], order_by="creation desc", limit_page_length=1000)
    conf = settings()
    return {"rows": rows, "sending_enabled": bool(conf.dispatch_enabled),
        "rfq_limit": int(conf.rfq_hourly_limit or 120),
        "normal_limit": int(conf.domain_hourly_limit or 60),
        "counts": {s: sum(row.state == s for row in rows) for s in
        ("Pending", "Queued", "Sent", "Error", "Rejected", "Cancelled")}}


def complete_email(body_html, sender, reply_to=None):
    """Add the sending mailbox's signature when the body has none, and quote the email
    being answered (which itself holds the earlier thread) when the reply has no quote."""
    from ipsol_comms.services.policy import add_signature, carries_signature, has_quoted_thread

    body = body_html or ""
    # The saved mailbox signature is added exactly as saved (HTML, design, colours) unless
    # the new text already carries it - or the sender's own saved user signature, picked in
    # the reply window. A plain "Best regards," is not a signature and no longer blocks it.
    signature = frappe.db.get_value("Email Account", {"email_id": (sender or "").strip()}, "signature")
    user_signature = frappe.db.get_value("User", frappe.session.user, "email_signature") or ""
    if signature and not (user_signature and carries_signature(body, user_signature)):
        body = add_signature(body, signature)
    if reply_to and not has_quoted_thread(body) and frappe.db.exists("Communication", reply_to):
        c = frappe.db.get_value("Communication", reply_to,
            ["sender", "sender_full_name", "recipients", "cc", "subject", "communication_date", "content"], as_dict=True)
        esc = frappe.utils.escape_html
        who = f"{c.sender_full_name} &lt;{esc(c.sender or '')}&gt;" if c.sender_full_name else esc(c.sender or "")
        head = (f"<p><b>From:</b> {who}<br><b>Sent:</b> {esc(frappe.utils.format_datetime(c.communication_date, 'dd-MM-yyyy HH:mm'))}"
                f"<br><b>To:</b> {esc(c.recipients or '')}" + (f"<br><b>Cc:</b> {esc(c.cc)}" if c.cc else "")
                + f"<br><b>Subject:</b> {esc(c.subject or '')}</p>")
        body += ('<div class="ipsol-quoted-thread"><hr style="border:none;border-top:1px solid #b5c4df;margin:14px 0">'
                 + head + '<blockquote style="margin:0 0 0 6px;padding-left:10px;border-left:2px solid #b5c4df">'
                 + (c.content or "") + "</blockquote></div>")
    return body


AUTOMATION_USERS = {"claude.agent@ipsol-intl.com"}


@frappe.whitelist(methods=["POST"])
def send_conversation(doctype, name, sender, to, subject, body_html,
                      cc=None, reply_to_communication=None, attachments=None, supplier=None,
                      reply_mode=None):
    doc = safe_scope(doctype, name, "email")
    company = doc.get("company")
    if doctype == "Request for Quotation":
        required = required_company_rfq_sender(company)
        if required and str(sender or "").strip().lower() != required:
            frappe.throw("RFQ replies/forwards must be sent from " + required)
    from ipsol_comms.services.common import CUSTOMER_DOCTYPES, CUSTOMER_SENDER_BLOCKED
    if doctype in CUSTOMER_DOCTYPES and str(sender or "").strip().lower() in CUSTOMER_SENDER_BLOCKED:
        from ipsol_comms.services.common import customer_is_pakistani
        if customer_is_pakistani(doctype, name):
            frappe.throw("Pakistani customers are answered from sales@ipsol-intl.com (or ahmad.ali@ipsol-intl.com when they wrote to Ahmad), not " + sender)
    resolve_sender(company, sender)
    tos = addr_list(to)
    ccs = addr_list(cc)
    if not tos or len(tos) > 10 or len(ccs) > 15:
        frappe.throw("Enter at least one recipient (maximum 10 To, 15 CC).")
    for email in tos + ccs:
        validate_email_address(email, throw=True)
    if doctype == "Request for Quotation":
        from ipsol_comms.services.confidentiality import check_supplier_email
        check_supplier_email(doc, subject, body_html)
        if supplier not in [x.supplier for x in doc.suppliers]:
            frappe.throw("Choose a supplier belonging to this RFQ.")
        # A supplier tile must never silently reply to other RFQ recipients.
        unrelated = {x.email_id.lower() for x in doc.suppliers if x.supplier != supplier and x.email_id}
        if unrelated.intersection(set(tos + ccs)):
            frappe.throw("Recipient belongs to another supplier on this RFQ.")
    if doctype == "Request for Quotation" and not reply_to_communication \
            and frappe.session.user in AUTOMATION_USERS \
            and frappe.db.exists("IPSOL Email Delivery", {"rfq": name, "supplier": supplier, "stage": "Initial",
                                                          "state": ["not in", ["Cancelled", "Rejected"]]}):
        # Owner rule: one RFQ email per supplier - the RFQ invitation with its PDF and the
        # signed template text. Details belong in the RFQ's message before it is submitted;
        # a later question goes as a reply in the supplier's thread, never a second new email.
        frappe.throw("The RFQ invitation (with its PDF) already went to this supplier. "
                     "Do not send a separate email: put details in the RFQ message before submitting, "
                     "or reply in the supplier's thread.")
    if reply_to_communication:
        criteria = {"scope_doctype": doctype, "scope_name": name,
            "communication": reply_to_communication, "state": "Included"}
        if doctype == "Request for Quotation":
            criteria["supplier"] = supplier
        linked = frappe.db.exists("IPSOL Conversation Link", criteria)
        if not linked:
            frappe.throw("Cannot reply to an email that is not linked to this document.")
    files = frappe.parse_json(attachments or "[]")
    if not isinstance(files, list) or len(files) > 15:
        frappe.throw("Maximum 15 attachments.")
    for file in files:
        document = frappe.get_doc("File", file)
        document.check_permission("read")
    # Owner protocol: every email carries the mailbox signature, and every reply /
    # forward carries the full earlier thread underneath - whoever built the body.
    body_html = complete_email(body_html, sender, reply_to_communication)
    delivery = _new_delivery(source=name if doctype == "Request for Quotation" else None,
        reference_doctype=doctype, reference_name=name, company=company, supplier=supplier,
        stage="Direct", sender=sender, to=", ".join(tos), cc=", ".join(ccs),
        subject=subject[:220], html=sanitize_html(body_html or ""), reply_to=reply_to_communication)
    delivery.db_set("attachments_json", json.dumps(files))
    # Answering an email (Reply / Reply all, not Forward) clears its "Needs reply".
    if reply_to_communication and reply_mode in ("reply", "replyall"):
        from ipsol_comms.services.conversations import mark_answered
        mark_answered(doctype, name, [reply_to_communication], supplier=supplier, include_earlier=True)
    frappe.enqueue("ipsol_comms.services.dispatch.process_queue", queue="long", enqueue_after_commit=True)
    return {"delivery": delivery.name, "state": delivery.state}
