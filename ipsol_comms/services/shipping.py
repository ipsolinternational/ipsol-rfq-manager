"""Phase 4: one Shipment File per shipment. The Packing List, Draft BL / AWB
instructions and the Commercial Invoice are printed from the same data."""

import frappe
from frappe.utils import cint, flt, nowdate

from ipsol_comms.services.costing_calc import next_revision
from ipsol_comms.services.shipping_calc import totals

SHIPPED = ("Shipped", "Arrived", "Delivered")


def _opportunity(doc):
    from ipsol_comms.services.cases import opportunity_for
    try:
        return opportunity_for(doc)
    except Exception:
        return None


MAX_PARTIAL_SHIPMENTS = 3


def partial_allowed(so):
    lc = so.get("custom_letter_of_credit")
    if lc and frappe.db.exists("Letter of Credit", lc):
        setting = frappe.db.get_value("Letter of Credit", lc, "partial_shipment")
        if setting:
            return setting == "Allowed"
    return (so.get("custom_partial_shipment") or "Not Allowed") == "Allowed"


def active_shipments(sales_order, exclude=None):
    filters = {"sales_order": sales_order, "status": ["!=", "Cancelled"]}
    if exclude:
        filters["name"] = ["!=", exclude]
    return frappe.get_all("Shipment File", filters=filters, fields=["name", "shipment_part"])


def check_shipment_limit(so, exclude=None):
    existing = active_shipments(so.name, exclude)
    allowed = partial_allowed(so)
    if existing and not allowed:
        frappe.throw(f"Partial shipment is not allowed for {so.name}: it already has Shipment File "
                     f"{existing[0].name}. Change Partial Shipment to Allowed (or as per the LC) to ship in parts.")
    if allowed and len(existing) >= MAX_PARTIAL_SHIPMENTS:
        frappe.throw(f"{so.name} already has {len(existing)} shipments; the maximum is {MAX_PARTIAL_SHIPMENTS}.")
    return existing


def name_shipment(doc):
    """SHP-<case>-01 (02, 03 for partial shipments); its packing list is PL-<case>-01-R00."""
    if doc.sales_order:
        so = frappe.get_doc("Sales Order", doc.sales_order)
        existing = check_shipment_limit(so)
        opp = _opportunity(so)
    else:   # indent shipment: the principal ships against the customer's PO
        existing = []
        opp = frappe.db.get_value("Indent Order", doc.get("indent_order"), "opportunity") if doc.get("indent_order") else None
    case_no = frappe.db.get_value("Opportunity", opp, "custom_case_no") if opp else None
    if case_no:
        frappe.db.sql("select name from `tabTrade File` where name=%s for update", case_no)
        used = [int(n.rsplit("-", 1)[1]) for n in frappe.get_all(
            "Shipment File", filters={"name": ["like", f"SHP-{case_no}-%"]}, pluck="name")
            if n.rsplit("-", 1)[1].isdigit()]
        part = max(used, default=0) + 1
        name = f"SHP-{case_no}-{part:02d}"
    else:
        from frappe.model.naming import make_autoname
        part = len(existing) + 1
        name = make_autoname("SHP-.YYYY.-.#####", doc=doc)
    doc.name = name
    doc.shipment_part = part
    doc.pl_no = name.replace("SHP-", "PL-", 1) + "-R00"


def calculate(doc):
    if doc.sales_order:
        so = frappe.db.get_value("Sales Order", doc.sales_order,
                                 ["customer", "company", "currency", "custom_pi_no", "po_no", "po_date"],
                                 as_dict=True) or {}
        doc.customer, doc.company, doc.currency = so.get("customer"), so.get("company"), so.get("currency")
        doc.pi_no, doc.po_no, doc.po_date = so.get("custom_pi_no"), so.get("po_no"), so.get("po_date")
        if frappe.get_meta("Sales Order").has_field("trade_file"):
            doc.trade_file = frappe.db.get_value("Sales Order", doc.sales_order, "trade_file")
    if doc.sales_order:
        so_doc = frappe.get_doc("Sales Order", doc.sales_order)
        doc.partial_shipment = "Allowed" if partial_allowed(so_doc) else "Not Allowed"
        if not doc.is_new() and doc.status != "Cancelled" and doc.has_value_changed("status") \
                and doc.get_doc_before_save() and doc.get_doc_before_save().status == "Cancelled":
            check_shipment_limit(so_doc, exclude=doc.name)
    elif doc.get("indent_order"):
        ind = frappe.db.get_value("Indent Order", doc.indent_order,
                                  ["customer", "company", "currency", "customer_po_no", "customer_po_date", "trade_file"],
                                  as_dict=True) or {}
        doc.customer, doc.company = doc.customer or ind.get("customer"), doc.company or ind.get("company")
        doc.currency, doc.trade_file = doc.currency or ind.get("currency"), doc.trade_file or ind.get("trade_file")
        doc.po_no, doc.po_date = doc.po_no or ind.get("customer_po_no"), doc.po_date or ind.get("customer_po_date")
    elif not doc.sales_order:
        frappe.throw("Link the Sales Order (trading) or the Indent Order (indent).")
    packages = [p.as_dict() for p in doc.packages]
    items = [i.as_dict() for i in doc.items]
    result = totals(packages, items, doc.mode)
    for row, values in zip(doc.packages, packages):
        row.cbm = values["cbm"]
    for row, values in zip(doc.items, items):
        row.amount = values["amount"]
    doc.update(result)
    if doc.status in SHIPPED and not doc.shipped_on:
        doc.shipped_on = doc.bl_awb_date or nowdate()


def on_shipment_update(doc):
    from ipsol_comms.services.cases import recompute
    try:
        opp = _opportunity(frappe.get_doc("Sales Order", doc.sales_order)) if doc.sales_order else \
            frappe.db.get_value("Indent Order", doc.get("indent_order"), "opportunity")
        if opp:
            recompute(opp, source=("Shipment File", doc.name))
    except Exception:
        frappe.log_error(title="IPSOL case status after shipment update failed")


def _shipper(company):
    co = frappe.get_doc("Company", company)
    addr = frappe.db.get_value("Dynamic Link", {"link_doctype": "Company", "link_name": company,
                                                "parenttype": "Address"}, "parent")
    lines = [co.company_name]
    if addr:
        a = frappe.get_doc("Address", addr)
        lines += [x for x in (a.address_line1, a.address_line2, ", ".join(filter(None, (a.city, a.country)))) if x]
    if co.get("phone_no"):
        lines.append(f"Tel: {co.phone_no}")
    if co.get("tax_id"):
        lines.append(("TRN: " if co.abbr == "NGT" else "NTN: ") + co.tax_id)
    return "\n".join(lines)


@frappe.whitelist()
def make_shipment_file(sales_order):
    """One click from the Sales Order: parties, route and every line still to ship."""
    so = frappe.get_doc("Sales Order", sales_order)
    if not frappe.has_permission("Shipment File", "create"):
        frappe.throw("Not permitted", frappe.PermissionError)
    if so.docstatus != 1:
        frappe.throw("Submit the Sales Order first.")
    check_shipment_limit(so)
    lc = frappe.get_doc("Letter of Credit", so.custom_letter_of_credit) \
        if so.get("custom_letter_of_credit") and frappe.db.exists("Letter of Credit", so.custom_letter_of_credit) else None
    shipped = {}
    for row in frappe.get_all("IPSOL Shipment Item", filters={"parenttype": "Shipment File",
                              "sales_order_item": ["in", [i.name for i in so.items]]},
                              fields=["sales_order_item", "qty", "parent"]):
        if frappe.db.get_value("Shipment File", row.parent, "status") != "Cancelled":
            shipped[row.sales_order_item] = shipped.get(row.sales_order_item, 0) + flt(row.qty)
    mode = {"Air": "Air", "Road": "Road", "Courier": "Courier"}.get(so.get("custom_shipment_mode") or "", "Sea")
    doc = frappe.new_doc("Shipment File")
    doc.update({
        "sales_order": so.name, "mode": mode, "shipper": _shipper(so.company),
        "consignee": (lc.consignee if lc and lc.consignee else so.get("custom_consignee")) or so.customer_name,
        "notify_party": (lc.notify_party if lc and lc.notify_party else so.get("custom_notify_party")),
        "incoterm": so.get("incoterm"), "named_place": so.get("named_place"),
        "freight_terms": "Collect" if (so.get("incoterm") or "") in ("EXW", "FCA", "FOB", "FAS") else "Prepaid",
        "port_of_loading": (lc.port_of_loading if lc and lc.port_of_loading else so.get("custom_port_of_loading")),
        "port_of_discharge": (lc.port_of_discharge if lc and lc.port_of_discharge
                              else so.get("custom_port_of_discharge")),
        "letter_of_credit": lc.name if lc else None,
        "bank_contract_no": so.get("custom_bank_contract_no"), "bank_contract_date": so.get("custom_bank_contract_date"),
        "goods_description": lc.goods_description if lc else None,
        "marks": f"{so.customer_name}\nPO No. {so.po_no or ''}\nMADE IN: ",
    })
    for item in so.items:
        pending = flt(item.qty) - shipped.get(item.name, 0)
        if pending <= 0:
            continue
        info = frappe.db.get_value("Item", item.item_code, ["customs_tariff_number", "country_of_origin",
                                                            "weight_per_unit", "weight_uom"], as_dict=True) or {}
        net = flt(info.get("weight_per_unit")) * pending if (info.get("weight_uom") or "Kg").lower().startswith("k") else 0
        doc.append("items", {"item_code": item.item_code, "customer_item_code": item.get("customer_item_code"),
                             "description": item.description, "qty": pending, "uom": item.uom,
                             "hs_code": info.get("customs_tariff_number"),
                             "country_of_origin": info.get("country_of_origin"),
                             "net_weight": net, "rate": item.rate, "sales_order_item": item.name})
    if not doc.items:
        frappe.throw("Everything on this Sales Order is already in a Shipment File.")
    origins = {i.country_of_origin for i in doc.items if i.country_of_origin}
    if len(origins) == 1:
        doc.country_of_origin = origins.pop()
    doc.insert()
    return doc.name


@frappe.whitelist()
def make_commercial_invoice(shipment_file):
    """One click: the Sales Invoice for exactly what is in this shipment."""
    from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

    sf = frappe.get_doc("Shipment File", shipment_file)
    if not frappe.has_permission("Sales Invoice", "create"):
        frappe.throw("Not permitted", frappe.PermissionError)
    if sf.sales_invoice and frappe.db.exists("Sales Invoice", {"name": sf.sales_invoice, "docstatus": ["<", 2]}):
        return sf.sales_invoice
    si = make_sales_invoice(sf.sales_order)
    qty = {i.sales_order_item: flt(i.qty) for i in sf.items if i.sales_order_item}
    si.items = [row for row in si.items if row.so_detail in qty]
    for row in si.items:
        row.qty = qty[row.so_detail]
    if not si.items:
        frappe.throw("Nothing left to invoice for this shipment.")
    si.custom_shipment_file = sf.name
    si.insert()
    sf.db_set("sales_invoice", si.name)
    return si.name


# --------------------------------------------------------- Sales Invoice
def si_before_validate(doc, method=None):
    from ipsol_comms.services.quotation import sync_freight_row
    if doc.docstatus != 0:
        return
    orders = {i.sales_order for i in doc.items if i.get("sales_order")}
    if len(orders) == 1:
        so = frappe.db.get_value("Sales Order", orders.pop(), ["custom_pi_no", "custom_payment_method",
                                 "custom_letter_of_credit", "custom_bank_contract_no", "custom_bank_contract_date",
                                 "custom_shipment_mode", "custom_port_of_loading", "custom_port_of_discharge"],
                                 as_dict=True) or {}
        for field, value in so.items():
            if value and doc.meta.has_field(field) and not doc.get(field):
                doc.set(field, value)
    sync_freight_row(doc)


def keep_posting_date(doc):
    """The FBR app resets every invoice to today on submit. Companies without
    FBR (NIKEON) keep the date entered on the draft (back-dated invoices)."""
    meta = frappe.get_meta("Company")
    if meta.has_field("custom_fbr_enabled") and cint(frappe.db.get_value("Company", doc.company, "custom_fbr_enabled")):
        return
    if doc.get("set_posting_time") and not doc.is_new():
        stored = frappe.db.get_value(doc.doctype, doc.name, ["posting_date", "posting_time"], as_dict=True)
        if stored and stored.posting_date:
            doc.posting_date = stored.posting_date
            doc.posting_time = stored.posting_time


def si_before_submit(doc, method=None):
    """Commercial Invoice number CI-<case>-Rnn for an export invoice (NIKEON, or
    any invoice with a Shipment File); IPSOL's local FBR invoices are untouched."""
    keep_posting_date(doc)
    export = bool(doc.get("custom_shipment_file")) or \
        frappe.get_cached_value("Company", doc.company, "abbr") == "NGT"
    if not export:
        return
    # commission / service invoices are not export invoices: no CI number
    if not doc.get("custom_shipment_file") and all(
            not frappe.get_cached_value("Item", i.item_code, "is_stock_item") for i in doc.items if i.item_code):
        return
    case_no = doc.get("trade_file")
    if not case_no:
        opp = _opportunity(doc)
        case_no = frappe.db.get_value("Opportunity", opp, "custom_case_no") if opp else None
    if case_no and not doc.get("custom_ci_no"):
        frappe.db.sql("select name from `tabTrade File` where name=%s for update", case_no)
        base = f"CI-{case_no}"
        part = cint(frappe.db.get_value("Shipment File", doc.custom_shipment_file, "shipment_part")) \
            if doc.get("custom_shipment_file") else 0
        if part:
            base = f"{base}-{part:02d}"            # CI-2026-00120-01 R00 for shipment part 1
        used = frappe.get_all("Sales Invoice", filters={"custom_ci_no": ["like", f"{base}-R%"]}, pluck="custom_ci_no")
        doc.custom_ci_no = f"{base}-R{next_revision(used, base):02d}"
    if doc.get("custom_shipment_file"):
        frappe.db.set_value("Shipment File", doc.custom_shipment_file, "sales_invoice", doc.name,
                            update_modified=False)


def shipment_for_invoice(si):
    if si.get("custom_shipment_file") and frappe.db.exists("Shipment File", si.custom_shipment_file):
        return frappe.get_doc("Shipment File", si.custom_shipment_file)
    return None


def shipment_line(sf, item_code):
    """Jinja helper: the shipment line (HS code, origin, weights) for an invoice item."""
    if not sf:
        return None
    return next((i for i in sf.items if i.item_code == item_code), None)


DEFAULT_SIGNATORY = "Syed Muhammad Wasi Nauman"


def doc_signatory(company):
    """Who signs and stamps the shipping / bank / delivery documents (CI, PL, BL/AWB draft, DN, bank covers).
    Set on the Company (Document Signatory); defaults to Syed Muhammad Wasi Nauman."""
    name = designation = None
    if company and frappe.get_meta("Company").has_field("custom_document_signatory"):
        name, designation = frappe.db.get_value("Company", company, ["custom_document_signatory",
                                                                      "custom_signatory_designation"]) or (None, None)
    return {"name": name or DEFAULT_SIGNATORY, "designation": designation or "Authorised Signatory",
            "company": frappe.db.get_value("Company", company, "company_name") if company else ""}


def _attach(sf, fname, content):
    for n in frappe.get_all("File", filters={"attached_to_doctype": "Shipment File", "attached_to_name": sf.name,
                                             "file_name": fname}, pluck="name"):
        frappe.delete_doc("File", n, ignore_permissions=True)
    f = frappe.get_doc({"doctype": "File", "file_name": fname, "attached_to_doctype": "Shipment File",
                        "attached_to_name": sf.name, "is_private": 1, "content": content})
    f.save(ignore_permissions=True)
    return f


def _merge(chunks):
    import io

    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    for chunk in chunks:
        for page in PdfReader(io.BytesIO(chunk)).pages:
            writer.add_page(page)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


@frappe.whitelist()
def cipl_pdf(shipment_file):
    """One click: the Commercial Invoice + Packing List + BL / AWB draft of a shipment in one PDF (review
    set for the customer and the forwarder), and - when the order is paid by LC or CAD / D/A - the
    bank's presentation form filled from the case, with a bank set (form + CI + PL) to print, sign and
    stamp. Wire-transfer orders get no bank form: the Proforma Invoice at readiness is enough."""
    from frappe.utils.pdf import get_pdf

    from ipsol_comms.services.bank_forms import bank_form_for

    sf = frappe.get_doc("Shipment File", shipment_file)
    sf.check_permission("read")
    parts = []
    if sf.sales_invoice:
        parts.append(("Sales Invoice", sf.sales_invoice, "IPSOL Commercial Invoice"))
    parts.append(("Shipment File", sf.name, "IPSOL Packing List"))
    if sf.mode in ("Sea", "Air"):
        parts.append(("Shipment File", sf.name,
                      "IPSOL Draft AWB Instruction" if sf.mode == "Air" else "IPSOL Draft BL Instruction"))
    rendered = {fmt: get_pdf(frappe.get_print(dt, dn, fmt)) for dt, dn, fmt in parts}
    f = _attach(sf, f"CIPL-{sf.name}.pdf", _merge([rendered[p[2]] for p in parts]))
    out = {"file_url": f.file_url, "file": f.name, "documents": [p[2] for p in parts], "bank_form": None}
    form = bank_form_for(sf)
    if form:
        fname, content = form
        bf = _attach(sf, fname, content)
        cipl = [rendered[k] for k in ("IPSOL Commercial Invoice", "IPSOL Packing List") if k in rendered]
        bs = _attach(sf, f"BANK-SET-{sf.name}.pdf", _merge([content] + cipl))
        out.update({"bank_form": fname, "bank_form_url": bf.file_url, "bank_form_file": bf.name,
                    "bank_set_url": bs.file_url, "bank_set_file": bs.name})
    return out


def _last_customer_email(opportunity):
    rows = frappe.get_all("Communication", filters={"reference_doctype": "Opportunity",
                          "reference_name": opportunity, "communication_type": "Communication",
                          "sent_or_received": "Received"},
                          fields=["name", "sender", "recipients", "cc", "subject", "email_account"],
                          order_by="communication_date desc", limit=1)
    return rows[0] if rows else None


@frappe.whitelist()
def review_pack(shipment_file):
    """Builds the document set (cipl_pdf) and returns ready-to-edit drafts: one to the customer
    (reply-all on the case's last customer email, from the mailbox the customer wrote to) and one to
    the hired forwarder. Nothing is sent here - the user reviews both drafts and presses Send."""
    sf = frappe.get_doc("Shipment File", shipment_file)
    sf.check_permission("read")
    opp = _opportunity(sf)
    if not opp:
        frappe.throw("No inquiry (Opportunity) found for this shipment - the drafts are sent from the case.")
    pack = cipl_pdf(shipment_file)
    transport = "AWB" if sf.mode == "Air" else "BL"
    ref = sf.po_no or sf.sales_order or sf.name
    last = _last_customer_email(opp)
    sender = None
    if last and last.email_account:
        sender = frappe.db.get_value("Email Account", last.email_account, "email_id")
    if not sender:  # the company's sales mailbox, never the no-reply account
        company = frappe.db.get_value("Opportunity", opp, "company") or sf.company
        accounts = frappe.get_all("Email Account", filters={"enable_outgoing": 1, "company": company},
                                  fields=["email_id"], limit_page_length=50)
        ids = [a.email_id for a in accounts if a.email_id and not a.email_id.lower().startswith("noreply")]
        sender = next((e for e in ids if e.lower().startswith("sales@")), ids[0] if ids else None)
    to = (last.sender if last else "") or frappe.db.get_value("Opportunity", opp, "contact_email") or ""
    cc = ", ".join(x for x in [(last.recipients if last else ""), (last.cc if last else "")] if x)
    cc = ", ".join(e.strip() for e in cc.split(",") if e.strip() and e.strip().lower() != (sender or "").lower())
    subject = (("Re: " + last.subject) if last and not (last.subject or "").lower().startswith("re:") else
               (last.subject if last else f"Shipping documents for review - PO {ref}"))
    body = (f"<p>Dear Sir,</p><p>Please find attached for your review the draft shipping documents for your "
            f"PO {ref}: Commercial Invoice, Packing List and draft {transport}.</p>"
            f"<p>Kindly check and confirm, or let us know any correction, so that we can finalise the "
            f"documents{' and present them to the bank' if pack.get('bank_form') else ''}.</p>")
    fwd_email = None
    if sf.forwarder_supplier:
        fwd_email = (frappe.db.get_value("Supplier", sf.forwarder_supplier, "email_id")
                     or frappe.db.get_value("Supplier", sf.forwarder_supplier, "custom_ipsol_rfq_email"))
    fwd_body = (f"<p>Dear Sir,</p><p>Please find attached the Commercial Invoice, Packing List and our draft "
                f"{transport} instructions for shipment {sf.name} ({sf.port_of_loading or ''} to "
                f"{sf.port_of_discharge or ''}).</p><p>Kindly prepare the draft {transport} accordingly and "
                f"share it for our approval before issue.</p>")
    return {"opportunity": opp, "files": [pack["file"]], "pack": pack,
            "customer": {"sender": sender, "to": to, "cc": cc, "subject": subject, "body": body,
                         "reply_to": last.name if last else None},
            "forwarder": {"sender": sender, "to": fwd_email or "", "cc": "",
                          "subject": f"Draft {transport} instructions - shipment {sf.name}", "body": fwd_body}}
