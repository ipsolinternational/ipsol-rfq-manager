"""Quotation: case-based numbering, default terms, freight line, approval,
follow-up reminders. Everything here is quick for the team: defaults are
filled in, and the only manual steps are Send for Approval and Approve."""

import frappe
from frappe.utils import cint, flt, getdate, now_datetime, nowdate

from ipsol_comms.services.costing import case_revision_name

APPROVER_ROLE = "Quotation Approver"
APPROVER_USERS = ("ahmad.ali@ipsol-intl.com",)
FOLLOW_UP_DAYS = (3, 7, 14)

# (fieldname, label) of every printable sales term, in print order.
TERM_FIELDS = (
    ("custom_origin__make", "Origin / Make"),
    ("custom_mtc", "MTC"),
    ("custom_marking_packing", "Marking & Packing"),
    ("custom_validity", "Validity"),
    ("custom_lead_time", "Delivery / Lead Time"),
    ("custom_payment_terms_text", "Payment Terms"),
    ("custom_taxes_text", "Taxes"),
    ("custom_tolerance", "Tolerance of Dimension"),
    ("custom_certificates", "Certificates"),
    ("custom_packing", "Packing"),
    ("custom_documentation", "Documentation"),
    ("custom_general_conditions", "General Conditions"),
    ("custom_bank_charges", "Bank Charges"),
    ("custom_additional_terms", "Additional Terms"),
)

DEFAULT_TERMS = {
    "NGT": {
        "custom_mtc": "Available; EN 10204 Type 3.1 certified copy shall be provided",
        "custom_marking_packing": "As per mill's standard",
        "custom_validity": "30 days from date of quotation",
        "custom_lead_time": "As mentioned against each item, from receipt of purchase order & agreed payment terms",
        "custom_payment_terms_text": "As agreed",
        "custom_tolerance": "According to the standard & specifications",
        "custom_certificates": "Manufacturer's quality certificates provided with shipment",
        "custom_packing": "Export-worthy packaging; fumigated wooden pallets where applicable",
        "custom_documentation": "Commercial invoice, packing list, bill of lading / airway bill; certificate of "
                                "origin (COO) available on request; legalization (invoice/COO) via chamber of "
                                "commerce at extra cost",
        "custom_general_conditions": "Delivery dates are indicative and subject to force majeure conditions, "
                                     "shipping space and regulatory clearances",
        "custom_bank_charges": "Bank charges inside Pakistan will be on purchaser account and outside Pakistan "
                               "charges will be on seller. We don't accept any bank charges from intermediary bank",
    },
    "IPSOL": {
        "custom_mtc": "Manufacturer's test certificate will be provided with delivery",
        "custom_validity": "15 days from date of quotation",
        "custom_lead_time": "As mentioned against each item, from receipt of purchase order",
        "custom_payment_method": "30 Days Net",
        "custom_payment_terms_text": "30 days net from date of delivery / invoice",
        "custom_taxes_text": "Prices are exclusive of sales tax (GST 18%). Income tax will be withheld as per law",
        "custom_tolerance": "According to the standard & specifications",
        "custom_packing": "Standard packing",
        "custom_documentation": "Sales tax invoice and delivery challan",
        "custom_general_conditions": "Subject to prior sale. Delivery subject to force majeure conditions",
    },
}


def _abbr(company):
    return frappe.get_cached_value("Company", company, "abbr") if company else None


@frappe.whitelist()
def term_defaults(company):
    return DEFAULT_TERMS.get(_abbr(company), {})


# ------------------------------------------------------------------ hooks
def before_insert(doc, method=None):
    """QTN-2026-00120-R00 for quotations of a case; others keep the normal series."""
    try:
        name, revision = case_revision_name("QTN", "Quotation", doc.get("opportunity"))
    except Exception:
        frappe.log_error(title="IPSOL quotation numbering failed")
        return
    if name:
        doc.name = name
        doc.custom_revision = revision
        doc.flags.name_set = True


LETTER_HEADS = {"NGT": "NIKEON", "IPSOL": "IPSOL"}


def company_letter_head(company):
    name = frappe.get_cached_value("Company", company, "default_letter_head") or LETTER_HEADS.get(_abbr(company))
    return name if name and frappe.db.exists("Letter Head", {"name": name, "disabled": 0}) else None


def before_validate(doc, method=None):
    if doc.docstatus == 0 and doc.company:
        own = company_letter_head(doc.company)
        if own and doc.get("letter_head") != own and (not doc.get("letter_head")
                                                      or doc.letter_head in LETTER_HEADS.values()):
            doc.letter_head = own          # the quotation's own company letter head
    if doc.is_new():
        for field, value in DEFAULT_TERMS.get(_abbr(doc.company), {}).items():
            if not doc.get(field):
                doc.set(field, value)
        if doc.get("opportunity") and not doc.get("custom_customer_ref"):
            doc.custom_customer_ref = frappe.db.get_value("Opportunity", doc.opportunity,
                                                         "custom_customer_rfq_number")
    # Customer RFQ Date = the day the inquiry was received (the Opportunity date),
    # unless someone typed a different date.
    if doc.docstatus == 0 and doc.get("opportunity") and doc.meta.has_field("custom_customer_ref_date") \
            and not doc.get("custom_customer_ref_date"):
        doc.custom_customer_ref_date = frappe.db.get_value("Opportunity", doc.opportunity, "transaction_date")
    if doc.docstatus == 0 and doc.meta.has_field("custom_payment_method"):
        from ipsol_comms.services.payment_terms import payment_text
        if doc.is_new() and not doc.get("custom_payment_method"):
            doc.custom_payment_method = _last_payment_term(doc)
        doc.custom_payment_terms_text = payment_text(doc.get("custom_payment_method"),
                                                     doc.get("custom_payment_terms_text"))
    from ipsol_comms.services.costing import sync_quotation_source
    sync_quotation_source(doc)
    sync_freight_row(doc)


def _last_payment_term(doc):
    """The customer's usual term: from their latest order, else latest quotation."""
    customer = doc.get("party_name") if doc.get("quotation_to") == "Customer" else None
    if not customer:
        return None
    for doctype, field in (("Sales Order", "customer"), ("Quotation", "party_name")):
        term = frappe.db.get_value(doctype, {field: customer, "company": doc.company, "docstatus": 1,
                                             "custom_payment_method": ["is", "set"]},
                                   "custom_payment_method", order_by="creation desc")
        if term:
            return term
    return None


def freight_label(doc):
    mode = (doc.get("custom_shipment_mode") or "").strip()
    return f"{mode} Freight + Docs".strip() if mode else "Freight + Docs"


def sync_freight_row(doc):
    """Freight + Docs charged to the customer is one 'Actual' charge row, so the
    totals, the Sales Order and the invoice all carry it."""
    if doc.docstatus != 0 or not doc.company:
        return
    account = frappe.db.get_value("Account", {"account_name": "Freight Recharged to Customer",
                                              "company": doc.company, "is_group": 0}, "name")
    amount = flt(doc.get("custom_freight_amount"))
    # Only the row this system manages ("... Freight + Docs"); rows added by hand stay.
    rows = [r for r in doc.get("taxes") or [] if r.get("account_head") == account and r.charge_type == "Actual"
            and (r.get("description") or "").endswith("Freight + Docs")]
    if not account:
        return
    if amount <= 0:
        for row in rows:
            doc.remove(row)
        return
    if rows:
        row = rows[0]
        for extra in rows[1:]:
            doc.remove(extra)
    else:
        row = doc.append("taxes", {"charge_type": "Actual", "account_head": account})
    row.tax_amount = amount
    row.description = freight_label(doc)
    row.cost_center = row.cost_center or frappe.get_cached_value("Company", doc.company, "cost_center")


def validate(doc, method=None):
    state = doc.get("workflow_state")
    if state == "Pending Approval" and doc.has_value_changed("workflow_state"):
        if not doc.get("custom_costing_sheet") and not doc.get("custom_landed_cost_sheet"):
            frappe.throw("Link the Costing Sheet (or the Landed Cost Sheet for an import through NIKEON) "
                         "before sending for approval, so Ahmad Ali can review the costing.")
        if doc.get("custom_landed_cost_sheet"):
            status = frappe.db.get_value("Landed Cost Sheet", doc.custom_landed_cost_sheet, "margin_status") or ""
            if "below the" in status:
                frappe.throw(f"Landed cost sheet {doc.custom_landed_cost_sheet}: {status}. Raise the margin first.")
        if doc.meta.has_field("custom_payment_method") and not doc.get("custom_payment_method"):
            frappe.throw("Pick the Payment Term before sending for approval.")


def _approvers():
    users = set(frappe.get_all("Has Role", filters={"role": APPROVER_ROLE, "parenttype": "User"}, pluck="parent"))
    return [u for u in users if u != "Administrator" and frappe.db.get_value("User", u, "enabled")]


def _close_todos(doc, users=None):
    filters = {"reference_type": "Quotation", "reference_name": doc.name, "status": "Open"}
    if users:
        filters["allocated_to"] = ["in", users]
    for name in frappe.get_all("ToDo", filters=filters, pluck="name"):
        frappe.db.set_value("ToDo", name, "status", "Closed")


def _todo(user, doc, text):
    if not user or frappe.db.exists("ToDo", {"reference_type": "Quotation", "reference_name": doc.name,
                                             "allocated_to": user, "status": "Open", "description": text}):
        return
    frappe.get_doc({"doctype": "ToDo", "allocated_to": user, "reference_type": "Quotation",
                    "reference_name": doc.name, "description": text, "date": nowdate(),
                    "priority": "High", "assigned_by": frappe.session.user}).insert(ignore_permissions=True)


def on_update(doc, method=None):
    try:
        if not doc.has_value_changed("workflow_state"):
            return
        state = doc.get("workflow_state")
        if state == "Pending Approval":
            if doc.get("custom_costing_sheet"):
                margin = frappe.db.get_value("Costing Sheet", doc.custom_costing_sheet, "margin_flag") or ""
            else:
                margin = (f"landed cost sheet {doc.custom_landed_cost_sheet}: "
                          + (frappe.db.get_value("Landed Cost Sheet", doc.custom_landed_cost_sheet,
                                                 "margin_status") or ""))
            for user in _approvers():
                _todo(user, doc, f"Approve quotation {doc.name} for {doc.customer_name} "
                                 f"({doc.currency} {flt(doc.grand_total):,.2f}). Margin check: {margin}")
        elif state == "Rejected":
            _close_todos(doc, _approvers())
            _todo(doc.owner, doc, f"Quotation {doc.name} was rejected by the approver: please revise.")
    except Exception:
        frappe.log_error(title="IPSOL quotation approval notice failed")


def on_submit(doc, method=None):
    _close_todos(doc)
    doc.db_set("custom_approved_on", now_datetime(), update_modified=False)


# -------------------------------------------------------------- follow-ups
def daily_follow_ups():
    """3, 7 and 14 days after approval with no order: a to-do for the case owner;
    at 14 days the approver gets one too."""
    if not frappe.get_meta("Quotation").has_field("custom_approved_on"):
        return
    today = getdate(nowdate())
    quotes = frappe.get_all("Quotation",
                            filters={"docstatus": 1, "status": ["in", ["Open", "Replied"]],
                                     "custom_approved_on": ["is", "set"]},
                            fields=["name", "custom_approved_on", "custom_followups_sent", "opportunity",
                                    "owner", "customer_name"], limit=2000)
    for q in quotes:
        try:
            age = (today - getdate(q.custom_approved_on)).days
            sent = cint(q.custom_followups_sent)
            due = [d for d in FOLLOW_UP_DAYS if age >= d]
            if len(due) <= sent:
                continue
            step = len(due)
            owner = (frappe.db.get_value("Opportunity", q.opportunity, "opportunity_owner")
                     if q.opportunity else None) or q.owner
            doc = frappe._dict(name=q.name)
            _todo(owner, doc, f"Follow up quotation {q.name} with {q.customer_name}: "
                              f"no order {due[-1]} days after it was sent.")
            if due[-1] in (7, 14):
                _follow_up_draft(q, due[-1])
            if due[-1] >= 14:
                for user in _approvers():
                    _todo(user, doc, f"Quotation {q.name} to {q.customer_name} has no order after 14 days.")
            frappe.db.set_value("Quotation", q.name, "custom_followups_sent", step, update_modified=False)
        except Exception:
            frappe.log_error(title="IPSOL quotation follow-up failed")
    frappe.db.commit()


def _follow_up_draft(q, days):
    """Day 7 and 14: a ready follow-up email for Ahmad's approval (sent in the customer's thread)."""
    from ipsol_comms.services.agent import ask
    last = None
    for dt, dn in (("Quotation", q.name), ("Opportunity", q.opportunity)):
        if dn:
            last = frappe.db.get_value("Communication", {"reference_doctype": dt, "reference_name": dn,
                                                         "communication_medium": "Email", "sent_or_received": "Sent"},
                                       "name", order_by="creation desc")
        if last:
            break
    number = quotation_number(q.name)
    text = (f"Dear Sir/Madam,\n\nWe refer to our quotation {number} submitted {days} days ago and would be glad to know "
            f"its status. Should you need any technical or commercial clarification, or a revised offer, please let us "
            f"know and we will respond promptly.\n\nWe look forward to your valued order.")
    ask(f"Follow-up {days} days - {number}", f"{q.customer_name}: no order {days} days after our quotation {number}. "
        f"Reply 'send' to send this follow-up in the customer's thread, or edit the text.", "Approval",
        q.opportunity, "Communication" if last else "Quotation", last or q.name, text)


def quotation_number(name):
    """QTN-2026-00120-R00 -> 'QTN-2026-00120 R00' for print."""
    head, sep, tail = (name or "").rpartition("-R")
    return f"{head} R{tail}" if sep and tail.isdigit() else name


def print_terms(doc):
    """[(label, value)] for the printout: incoterm, shipment and currency are
    built from their fields, the rest come from the term fields."""
    rows = []
    place = (doc.get("named_place") or "").strip()
    incoterm = " ".join(x for x in (doc.get("incoterm"), place) if x)
    by_field = {f: l for f, l in TERM_FIELDS}
    for field, label in TERM_FIELDS:
        value = (doc.get(field) or "").strip()
        if field == "custom_lead_time" and incoterm:
            rows.append(("Incoterms", incoterm + " (Incoterms 2020)"))
            if doc.get("custom_shipment_mode"):
                rows.append(("Shipment", doc.custom_shipment_mode))
            ports = " to ".join(x for x in (doc.get("custom_port_of_loading"), doc.get("custom_port_of_discharge")) if x)
            if ports:
                rows.append(("Ports", ports))
        if field == "custom_taxes_text" and doc.get("currency"):
            rows.append(("Prices", f"Prices are in {doc.currency}"))
        if value:
            rows.append((by_field[field], value))
    return rows


def print_totals(doc):
    """Totals block. The Incoterm is already stated in the offer, so the lines
    are plain: Ex Works + Freight + Docs = Total (or Sub Total + taxes = Total)."""
    freight = flt(doc.get("custom_freight_amount"))
    rows = []
    if freight:
        rows.append(("Ex Works", doc.net_total))
        rows.append(("Freight + Docs", freight))
        others = [t for t in doc.taxes or [] if t.description != freight_label(doc)]
    else:
        rows.append(("Sub Total" if doc.taxes else "Total", doc.net_total))
        others = list(doc.taxes or [])
    for tax in others:
        rows.append((tax.description or tax.account_head, tax.tax_amount_after_discount_amount or tax.tax_amount))
    if flt(doc.discount_amount):
        rows.append(("Discount", -flt(doc.discount_amount)))
    if len(rows) > 1:
        rows.append(("Total", doc.grand_total))
    if doc.get("custom_landed_cost_sheet") and len(rows) > 1:
        # delivered PKR offer: Total excluding GST, GST, Total including GST
        rows[0] = ("Total excluding GST", rows[0][1])
        rows[-1] = ("Total including GST", rows[-1][1])
    return rows


@frappe.whitelist()
def offer_pdf(quotation):
    """The approved quotation as a PDF on its company letter head, attached to the
    Quotation (private) so it can be sent from the customer conversation."""
    doc = frappe.get_doc("Quotation", quotation)
    if not frappe.has_permission("Quotation", "read", doc=doc):
        frappe.throw("Not permitted", frappe.PermissionError)
    if doc.docstatus != 1:
        frappe.throw("The offer can be sent once the quotation is approved.")
    number = quotation_number(doc.name)
    file_name = f"{number}.pdf"
    existing = frappe.get_all("File", filters={"attached_to_doctype": "Quotation", "attached_to_name": doc.name,
                                               "file_name": file_name}, pluck="name", limit=1)
    if existing:
        return {"name": existing[0], "file_name": file_name, "number": number}
    pdf = frappe.get_print("Quotation", doc.name, print_format="IPSOL Quotation", doc=doc, as_pdf=True,
                           letterhead=company_letter_head(doc.company))
    file = frappe.get_doc({"doctype": "File", "file_name": file_name, "attached_to_doctype": "Quotation",
                           "attached_to_name": doc.name, "is_private": 1, "content": pdf})
    file.insert(ignore_permissions=True)
    return {"name": file.name, "file_name": file_name, "number": number}


@frappe.whitelist()
def offer_files(quotation):
    """The offer PDFs in the customer's format: priced, plus unpriced when the customer wants both."""
    files = [offer_pdf(quotation)]
    doc = frappe.get_doc("Quotation", quotation)
    fmt = frappe.db.get_value("Customer", doc.party_name, "custom_ipsol_offer_format") \
        if doc.quotation_to == "Customer" and frappe.get_meta("Customer").has_field("custom_ipsol_offer_format") else None
    if fmt == "Priced + Unpriced" and frappe.db.exists("Print Format", "IPSOL Quotation (Unpriced)"):
        number = quotation_number(doc.name)
        name = f"{number} - Unpriced.pdf"
        existing = frappe.get_all("File", filters={"attached_to_doctype": "Quotation", "attached_to_name": doc.name,
                                                   "file_name": name}, pluck="name", limit=1)
        if existing:
            files.append({"name": existing[0], "file_name": name, "number": number})
        else:
            pdf = frappe.get_print("Quotation", doc.name, print_format="IPSOL Quotation (Unpriced)", doc=doc,
                                   as_pdf=True, letterhead=company_letter_head(doc.company))
            f = frappe.get_doc({"doctype": "File", "file_name": name, "attached_to_doctype": "Quotation",
                                "attached_to_name": doc.name, "is_private": 1, "content": pdf})
            f.insert(ignore_permissions=True)
            files.append({"name": f.name, "file_name": name, "number": number})
    return files


def description_chunks(description, item_name=None):
    """Jinja: the description in printable blocks (see print_utils)."""
    from ipsol_comms.services.print_utils import description_chunks as chunks
    if item_name and (description or "").strip() == item_name.strip():
        return [[]]
    return chunks(description)


def readable_chunks(description, item_name=None):
    """Jinja: the description in the readable style, in printable blocks."""
    from ipsol_comms.services.print_utils import readable_chunks as chunks
    return chunks(description, item_name)


def item_description(description, item_name=None, item_code=None):
    """Jinja: item name in bold + the readable description."""
    from ipsol_comms.services.print_utils import named_description
    return named_description(description, item_name, item_code)
