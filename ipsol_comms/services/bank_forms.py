"""The bank's own presentation forms (Emirates NBD), filled from the case: the LC presentation
for a Letter of Credit, the export collection form for a CAD / D/A collection. Wire-transfer
(TT / advance) shipments need no bank form - the Proforma Invoice at readiness is enough.

The blank AcroForm PDFs live in ipsol_comms/bank_forms/. Mapping is pure (unit-tested);
filling uses pypdf."""

import io
import os
import re

LC_FORM = "enbd_export_lc_presentation.pdf"
COLLECTION_FORM = "enbd_export_collection.pdf"

# LC form rows "Org.n" / "Copy .n", top to bottom
LC_ROWS = (("Bill of Exchange", ("exchange", "draft")), ("Invoice", ("invoice",)),
           ("Bill of lading", ("lading", " bl")), ("Airway Bill", ("airway", "air waybill", "awb")),
           ("Certificate of Origin", ("origin",)), ("Insurance", ("insurance",)),
           ("Packing List", ("packing",)), ("Others", ()))
# collection form rows: field suffix -> keywords
COLLECTION_ROWS = (("Airway bill", ("airway", "air waybill", "awb")), ("Beneficiary certificate", ("beneficiary",)),
                   ("Bill of exchange", ("exchange", "draft")), ("Bill of lading", ("lading",)),
                   ("Certificate of origin", ("certificate of origin", "coo")),
                   ("Certificate of quality", ("quality", "mill test", "mtc")),
                   ("Commercial invoices", ("commercial invoice", "invoice")),
                   ("Courierpostal receipt", ("courier", "postal")), ("Customs invoices", ("customs invoice",)),
                   ("Delivery note", ("delivery note",)), ("Inspection certificate", ("inspection",)),
                   ("Packing list", ("packing",)), ("Reexport certificate of origin", ("re-export", "reexport")),
                   ("Shipping company certificate", ("shipping company",)), ("Truck receipt", ("truck",)),
                   ("Other documents", ()))


def _money(currency, amount):
    return f"{currency or ''} {float(amount or 0):,.2f}".strip()


def _lines(text):
    return [x.strip() for x in (text or "").replace("\r", "").split("\n") if x.strip()]


def match_documents(rows, documents, mode=None):
    """{row label: (originals, copies)} from the LC / CAD document checklist. A document that
    fits no row goes to the last ('Others'). Pure."""
    out = {}
    for doc in documents or []:
        name = " " + (doc.get("document") or "").lower()
        label = None
        for row_label, keys in rows:
            if keys and any(k in name for k in keys):
                label = row_label
                break
        label = label or rows[-1][0]
        o, c = out.get(label, (0, 0))
        out[label] = (o + int(doc.get("originals") or 0), c + int(doc.get("copies") or 0))
    return out


def default_documents(mode):
    """The usual set when the LC / CAD checklist is empty."""
    transport = "Air Waybill" if mode == "Air" else "Bill of Lading"
    return [{"document": "Commercial Invoice", "originals": 3, "copies": 3},
            {"document": "Packing List", "originals": 3, "copies": 3},
            {"document": transport, "originals": 1 if mode == "Air" else 3, "copies": 3},
            {"document": "Certificate of Origin", "originals": 1, "copies": 2}]


def lc_values(ctx):
    """Field values for the ENBD 'Presentation of documents under export LC' form. Pure.
    ctx: date, company, branch, account, lc_no, lc_issue_date, issuing_bank, advising_bank,
    lc_currency, lc_amount, tenor, usance_days, inv_currency, inv_amount, invoice_no, mode,
    documents, contact, tel."""
    acc = ctx.get("account") or ""
    tenor = ctx.get("tenor") or "At Sight"
    if tenor == "Usance" and ctx.get("usance_days"):
        tenor = f"Usance {ctx['usance_days']} days"
    v = {"Date1_af_date": ctx.get("date") or "", "Branch": ctx.get("branch") or "",
         "Account title/Name": ctx.get("company") or "", "1": acc, "2": acc, "3": "",
         "Lc.No": ctx.get("lc_no") or "", "Issued On": ctx.get("lc_issue_date") or "",
         "Issuing Bank": " ".join(_lines(ctx.get("issuing_bank"))[:1]),
         "Advising Bank": " ".join(_lines(ctx.get("advising_bank"))[:1]),
         "LC.  currency and amount": _money(ctx.get("lc_currency"), ctx.get("lc_amount")),
         "Tenor": tenor, "Currency and amount": _money(ctx.get("inv_currency"), ctx.get("inv_amount")),
         "Invoice No": ctx.get("invoice_no") or "",
         "Total Invoice": _money(ctx.get("inv_currency"), ctx.get("inv_amount")),
         "Contact Person": ctx.get("contact") or "", "Tel. No": ctx.get("tel") or ""}
    docs = ctx.get("documents") or default_documents(ctx.get("mode"))
    got = match_documents(LC_ROWS, docs)
    for i, (label, _keys) in enumerate(LC_ROWS, start=1):
        o, c = got.get(label, (0, 0))
        v[f"Org.{i}"] = str(o) if o else ""
        v[f"Copy .{i}"] = str(c) if c else ""
    # check documents, certify compliance, credit proceeds (the usual instruction)
    checks = {"Check Box4": "/Yes"}
    return v, checks


def _swift(text):
    m = re.search(r"\b(?:swift|bic)\b[^A-Z0-9]*([A-Z0-9]{8,11})", text or "", re.I)
    return m.group(1).upper() if m else ""


def collection_values(ctx):
    """Field values for the ENBD 'Presentation of export collection documents' form. Pure.
    ctx: date, bill_ref, currency, amount, drawee (text), drawee_tel, collecting_bank (text),
    tenor ('D/P at Sight' / 'D/A (Acceptance)'), da_days, documents, mode, instructions (list),
    account, signatory, company."""
    drawee = _lines(ctx.get("drawee"))
    bank = [x for x in _lines(ctx.get("collecting_bank")) if not re.match(r"(swift|bic)\b", x, re.I)]
    cur = ctx.get("currency") or ""
    v = {"Date_2": ctx.get("date") or "",
         "This collection is subject to the uniform rules for collection international chamber of commerce publication number 522 1995 Revision": ctx.get("bill_ref") or "",
         "CCYBill amount": _money(cur, ctx.get("amount")),
         "Drawee name": drawee[0] if drawee else "",
         "Address": ", ".join(drawee[1:-1]) if len(drawee) > 2 else ", ".join(drawee[1:]),
         "City name": drawee[-1] if len(drawee) > 2 else "",
         "Contact number": ctx.get("drawee_tel") or "",
         "Collecting bank": bank[0] if bank else "",
         "Address_2": ", ".join(bank[1:-1]) if len(bank) > 2 else ", ".join(bank[1:]),
         "address": bank[-1] if len(bank) > 2 else "",
         "Swift ID": _swift(ctx.get("collecting_bank")),
         "Charges to be debited to our": cur, "Account number": ctx.get("account") or "",
         "Proceeds to be credited to our": cur, "Account number_2": ctx.get("account") or "",
         "Text100": ctx.get("signatory") or "", "Text1001": ctx.get("tel") or ""}
    for i, line in enumerate((ctx.get("instructions") or [])[:4], start=1):
        v[f"SPECIAL INSTRUCTIONSRow{i}"] = line
    checks = {}
    if (ctx.get("tenor") or "").startswith("D/A"):
        checks["Check Box6"] = "/Yes"
        v["DA_2"] = str(ctx.get("da_days") or "")
    else:
        checks["Check Box5"] = "/Yes"
    docs = ctx.get("documents") or default_documents(ctx.get("mode"))
    got = match_documents(COLLECTION_ROWS, docs)
    for label, _keys in COLLECTION_ROWS:
        o, c = got.get(label, (0, 0))
        v["Original" + label] = str(o) if o else ""
        v["Copy" + label] = str(c) if c else ""
    return v, checks


def fill_pdf(path, values, checks):
    """Fill an AcroForm PDF; returns bytes. Text fields by name, check boxes set to their on state."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, NumberObject

    writer = PdfWriter(clone_from=PdfReader(path))
    _strip_scripts(writer)
    for page in writer.pages:
        # comb / length-limited boxes: a longer value (IBAN, our CI number) is printed in full
        for annot in page.get("/Annots") or []:
            a = annot.get_object()
            for obj in (a, a.get("/Parent").get_object() if a.get("/Parent") else None):
                if obj is None:
                    continue
                name = obj.get("/T")
                if name in values and "/MaxLen" in obj and len(str(values[name])) > int(obj["/MaxLen"]):
                    del obj[NameObject("/MaxLen")]
                    if "/Ff" in obj:
                        obj[NameObject("/Ff")] = NumberObject(int(obj["/Ff"]) & ~(1 << 24))
        writer.update_page_form_field_values(page, values, auto_regenerate=False)
        for annot in page.get("/Annots") or []:
            a = annot.get_object()
            name = a.get("/T") or (a.get("/Parent") or {}).get("/T")
            if name in checks:
                state = NameObject(checks[name])
                a[NameObject("/AS")] = state
                target = a.get("/Parent").get_object() if a.get("/Parent") and not a.get("/T") else a
                target[NameObject("/V")] = state
    writer.set_need_appearances_writer(True)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _strip_scripts(writer):
    """The bank's forms carry field-format JavaScript; ERPNext refuses PDFs with scripts, and the
    filled copy needs none."""
    from pypdf.generic import NameObject
    root = writer._root_object
    for key in ("/OpenAction", "/AA"):
        if key in root:
            del root[NameObject(key)]
    names = root.get("/Names")
    if names is not None and "/JavaScript" in names.get_object():
        del names.get_object()[NameObject("/JavaScript")]
    acro = root.get("/AcroForm")
    fields = list(acro.get_object().get("/Fields") or []) if acro is not None else []
    seen = set()
    stack = fields + [a for page in writer.pages for a in (page.get("/Annots") or [])]
    while stack:
        obj = stack.pop().get_object()
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        for key in ("/AA", "/A"):
            if key in obj and (key == "/AA" or obj[key].get_object().get("/S") == "/JavaScript"):
                del obj[NameObject(key)]
        stack += list(obj.get("/Kids") or [])
    for page in writer.pages:
        if "/AA" in page:
            del page[NameObject("/AA")]
    # objects left behind by the removed actions are still written: empty them
    from pypdf.generic import DictionaryObject
    for obj in writer._objects:
        if isinstance(obj, DictionaryObject) and ("/JS" in obj or obj.get("/S") == "/JavaScript"):
            for key in list(obj.keys()):
                del obj[key]


def form_path(name):
    return os.path.join(os.path.dirname(os.path.dirname(__file__)), "bank_forms", name)


def _fmt(d):
    import frappe
    return frappe.utils.formatdate(d, "dd/MM/yyyy") if d else ""


def bank_form_for(sf):
    """(file name, pdf bytes) of the bank form this shipment needs, or None (TT / advance cases)."""
    import frappe
    from ipsol_comms.services.shipping import doc_signatory

    so = frappe.get_doc("Sales Order", sf.sales_order) if sf.get("sales_order") else None
    lc_name = (so.get("custom_letter_of_credit") if so else None) or (
        sf.letter_of_credit if sf.get("letter_of_credit") and frappe.db.exists("Letter of Credit", sf.letter_of_credit) else None)
    if not lc_name and sf.get("letter_of_credit"):
        lc_name = frappe.db.get_value("Letter of Credit", {"lc_no": sf.letter_of_credit}, "name")
    cad_name = so.get("custom_cad_collection") if so else None
    if not cad_name and so:
        cad_name = frappe.db.get_value("CAD Collection", {"sales_order": so.name, "status": ["!=", "Cancelled"]}, "name")
    if not lc_name and not cad_name:
        return None
    si = frappe.get_doc("Sales Invoice", sf.sales_invoice) if sf.get("sales_invoice") else None
    co = frappe.get_doc("Company", sf.company)
    bank = None
    bank_name = (so.get("custom_our_bank_account") if so else None)
    if bank_name:
        bank = frappe.get_doc("Bank Account", bank_name)
    account = (bank.bank_account_no or bank.iban) if bank else ""
    sg = doc_signatory(sf.company)
    from ipsol_comms.services.quotation import quotation_number
    inv_no = quotation_number(si.get("custom_ci_no") or si.name) if si else ""
    inv_cur = si.currency if si else (so.currency if so else "")
    inv_amt = si.grand_total if si else (so.grand_total if so else 0)
    today = _fmt(frappe.utils.nowdate())
    if lc_name:
        lc = frappe.get_doc("Letter of Credit", lc_name)
        ctx = {"date": today, "company": co.company_name, "branch": bank.branch_code if bank else "",
               "account": account, "lc_no": lc.lc_no, "lc_issue_date": _fmt(lc.issue_date),
               "issuing_bank": lc.issuing_bank, "advising_bank": lc.advising_bank,
               "lc_currency": lc.currency, "lc_amount": lc.lc_amount, "tenor": lc.tenor,
               "usance_days": lc.usance_days, "inv_currency": inv_cur, "inv_amount": inv_amt,
               "invoice_no": inv_no, "mode": sf.mode,
               "documents": [d.as_dict() for d in lc.documents], "contact": sg["name"], "tel": co.phone_no}
        values, checks = lc_values(ctx)
        return f"LC-Presentation-{sf.name}.pdf", fill_pdf(form_path(LC_FORM), values, checks)
    cad = frappe.get_doc("CAD Collection", cad_name)
    instr = []
    if cad.bank_contract_no:
        instr.append(f"Bank contract {cad.bank_contract_no}" + (f" dated {_fmt(cad.bank_contract_date)}" if cad.bank_contract_date else ""))
    if cad.po_no or (so and so.po_no):
        instr.append(f"Buyer's PO {cad.po_no or so.po_no}; invoice {inv_no}")
    instr.append("Release documents against " + ("acceptance" if (cad.tenor or "").startswith("D/A") else "payment") + " only")
    instr.append("Collecting bank charges for drawee's account; do not protest")
    ctx = {"date": today, "bill_ref": inv_no, "currency": cad.currency or inv_cur, "amount": cad.amount or inv_amt,
           "drawee": cad.drawee or (sf.notify_party or ""), "collecting_bank": cad.collecting_bank,
           "tenor": cad.tenor, "da_days": cad.da_days, "documents": [d.as_dict() for d in cad.documents],
           "mode": sf.mode, "instructions": instr, "account": account, "signatory": sg["name"],
           "company": co.company_name, "tel": co.phone_no}
    values, checks = collection_values(ctx)
    return f"Export-Collection-{sf.name}.pdf", fill_pdf(form_path(COLLECTION_FORM), values, checks)
