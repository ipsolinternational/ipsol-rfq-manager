"""IPSOL landed cost in PKR for goods bought from NIKEON (or any foreign supplier):
duties and taxes from the PCT code, local charges from a template, IPSOL margin,
and the PKR quotation with GST."""

import csv
import io
import json

import frappe
from frappe.utils import cint, flt, now_datetime, nowdate

from ipsol_comms.services import landed_logic as logic
from ipsol_comms.services.landed_logic import _norm_code, hs_rows, parse_slabs, parse_tariff_text, rate_rows, rd_listed

IPSOL = "IPSOL INTERNATIONAL (PRIVATE) LIMITED"
LINE_RATES = ("customs_duty", "additional_customs_duty", "regulatory_duty", "federal_excise_duty", "sales_tax")
LINE_OUT = ("amount_foreign", "cif_pkr", "assessable_value", "customs_duty_amount", "acd_amount", "rd_amount",
            "fed_amount", "sales_tax_amount", "vat_amount", "income_tax_amount", "charges", "contingency",
            "landed_cost", "unit_landed", "applied_margin", "selling_rate", "selling_amount", "floor_rate",
            "below_floor")
TOTALS = {"cif_pkr": "cif_pkr", "assessable_value": "assessable_value", "customs_duty_amount": "customs_duty_amount",
          "acd_amount": "acd_amount", "rd_amount": "rd_amount", "fed_amount": "fed_amount",
          "sales_tax_amount": "sales_tax_amount", "vat_amount": "vat_amount",
          "income_tax_amount": "income_tax_amount", "charges_total": "charges", "contingency": "contingency",
          "cash_at_port": "cash_at_port", "landed_cost": "landed_cost", "selling_total": "selling_total",
          "gst": "gst", "total_with_gst": "total_with_gst", "margin_amount": "margin_amount",
          "margin_percent": "margin_percent", "effective_rate": "effective_rate"}


def ensure_setup():
    """Fields, templates and defaults of the landed-cost flow; normally made on
    migrate, made here if a migrate skipped them (cheap check)."""
    if frappe.get_meta("Opportunity").has_field("custom_linked_inquiry") and \
            frappe.db.get_single_value("Landed Cost Settings", "default_margin") and \
            frappe.db.exists("Landed Cost Template", {"shipment_mode": "Sea"}):
        return
    from ipsol_comms.setup import ensure_landed_cost

    ensure_landed_cost()
    frappe.clear_cache(doctype="Opportunity")
    frappe.clear_document_cache("Landed Cost Settings", "Landed Cost Settings")


@frappe.whitelist()
def run_setup():
    frappe.only_for(("System Manager", "Accounts Manager", "Sales Manager"))
    ensure_setup()
    return True


def settings():
    ensure_setup()
    return frappe.get_cached_doc("Landed Cost Settings")


def bank_rate(currency, date=None):
    if not currency or currency == "PKR":
        return 1.0
    from erpnext.setup.utils import get_exchange_rate

    return flt(get_exchange_rate(currency, "PKR", date or nowdate())) or 0.0


def _defaults(doc, s):
    if doc.is_new() or not doc.effective_rate:
        for field, value in (("fx_buffer", s.fx_buffer), ("landing_percent", s.landing_percent),
                             ("default_margin", s.default_margin), ("margin_floor", s.margin_floor)):
            if doc.get(field) in (None, ""):
                doc.set(field, value)
        if doc.get("contingency_percent") in (None, ""):
            doc.contingency_percent = s.contingency_sea if doc.shipment_mode in ("Sea", "Road") else s.contingency_air
        if doc.get("insurance_percent") in (None, ""):
            doc.insurance_percent = 0 if doc.price_basis in ("CIF", "CIP") else s.insurance_percent
    if doc.price_basis in ("CIF", "CIP"):
        doc.insurance_percent = 0
    if not flt(doc.bank_rate):
        doc.bank_rate = bank_rate(doc.currency)
    if not flt(doc.bank_rate):
        frappe.throw(f"Enter the bank selling rate for {doc.currency} (no exchange rate found in ERPNext).")


def _fill_pct(line):
    """Rates come from the PCT code unless someone typed their own (with a reason)."""
    if not line.pct_code and line.item_code:
        line.pct_code = frappe.get_cached_value("Item", line.item_code, "custom_pct_code") \
            if frappe.get_meta("Item").has_field("custom_pct_code") else None
    if not line.pct_code or line.rate_note:
        return
    pct = frappe.get_cached_doc("PCT Code", line.pct_code)
    line.customs_duty = pct.customs_duty
    line.acd_from_slab = pct.acd_from_slab
    line.additional_customs_duty = pct.additional_customs_duty
    line.regulatory_duty = pct.regulatory_duty
    line.federal_excise_duty = pct.federal_excise_duty
    line.sales_tax = pct.sales_tax
    line.income_tax_part = pct.income_tax_part or "III"


def calculate(doc):
    s = settings()
    doc.company = doc.company or IPSOL
    if doc.opportunity:
        opp = frappe.db.get_value("Opportunity", doc.opportunity,
                                  ["custom_case_no", "customer_name", "party_name"], as_dict=True) or {}
        doc.case_no = opp.get("custom_case_no")
        doc.customer_name = opp.get("customer_name") or opp.get("party_name")
    _defaults(doc, s)
    lines = []
    for row in doc.lines:
        _fill_pct(row)
        if row.item_code and not row.uom:
            row.uom = frappe.get_cached_value("Item", row.item_code, "stock_uom")
        lines.append({"qty": row.qty, "rate_foreign": row.rate_foreign, "weight_kg": row.weight_kg,
                      "customs_duty": row.customs_duty,
                      "additional_customs_duty": None if cint(row.acd_from_slab) else row.additional_customs_duty,
                      "regulatory_duty": row.regulatory_duty, "federal_excise_duty": row.federal_excise_duty,
                      "sales_tax": row.sales_tax if row.sales_tax not in (None, "") else None,
                      "income_tax_part": row.income_tax_part,
                      "margin_percent": flt(row.margin_percent) or None})
    charges = [{"basis": c.basis, "rate": c.rate, "quantity": c.quantity, "allocate_by": c.allocate_by}
               for c in doc.charges]
    params = {"bank_rate": doc.bank_rate, "fx_buffer": doc.fx_buffer, "insurance_percent": doc.insurance_percent,
              "landing_percent": doc.landing_percent, "sales_tax": s.sales_tax,
              "value_addition_tax": s.value_addition_tax, "customer_gst": s.customer_gst,
              "it_rates": {"I": s.it_part_i, "II": s.it_part_ii, "III": s.it_part_iii},
              "acd_slabs": parse_slabs(s.acd_slabs), "contingency_percent": doc.contingency_percent,
              "default_margin": doc.default_margin, "margin_floor": doc.margin_floor,
              "input_tax_recoverable": cint(doc.input_tax_recoverable)}
    totals = logic.compute(lines, charges, params)
    for row, values in zip(doc.lines, lines):
        for key in LINE_OUT:
            row.set(key, values.get(key))
        if cint(row.acd_from_slab):
            row.additional_customs_duty = values["additional_customs_duty_used"]
    for row, values in zip(doc.charges, charges):
        row.amount = values.get("amount")
    for field, key in TOTALS.items():
        doc.set(field, totals[key])
    floor = flt(doc.margin_floor)
    doc.margin_status = (f"{totals['below_floor']} line(s) below the {floor:g}% floor" if totals["below_floor"]
                         else f"OK: {flt(totals['margin_percent'], 1):g}% (floor {floor:g}%)")
    missing = unchecked_codes(doc)
    if missing:
        doc.margin_status += " · " + missing
    doc.rates_snapshot = json.dumps({"date": nowdate(), "bank_rate": doc.bank_rate,
                                     "rate_used": round(totals["effective_rate"], 4),
                                     "it": params["it_rates"], "acd_slabs": params["acd_slabs"],
                                     "sales_tax": s.sales_tax, "vat": s.value_addition_tax,
                                     "lines": [{"pct": r.pct_code, "cd": r.customs_duty,
                                                "acd": r.additional_customs_duty, "rd": r.regulatory_duty,
                                                "fed": r.federal_excise_duty} for r in doc.lines]})


def unchecked_codes(doc):
    """'' when every line has a PCT code whose regulatory duty was checked."""
    no_code = [str(r.idx) for r in doc.lines if not r.pct_code]
    codes = sorted({r.pct_code for r in doc.lines if r.pct_code})
    unchecked = [c for c in codes if not cint(frappe.db.get_value("PCT Code", c, "rd_checked"))]
    parts = []
    def short(items, n=5):
        return ", ".join(items[:n]) + (f" +{len(items) - n} more" if len(items) > n else "")

    if no_code:
        parts.append(f"PCT code missing on {len(no_code)} line(s): {short(no_code)}")
    if unchecked:
        parts.append(f"RD not checked on {len(unchecked)} code(s): {short(unchecked)}")
    return "; ".join(parts)


# ------------------------------------------------------------------ actions
def _check(doctype, name, perm="write"):
    doc = frappe.get_doc(doctype, name)
    if not frappe.has_permission(doctype, perm, doc=doc):
        frappe.throw("Not permitted", frappe.PermissionError)
    return doc


@frappe.whitelist()
def apply_template(sheet, template):
    ensure_setup()
    doc = _check("Landed Cost Sheet", sheet)
    tpl = frappe.get_doc("Landed Cost Template", template)
    doc.template = template
    doc.shipment_mode = tpl.shipment_mode or doc.shipment_mode
    doc.entry_point = tpl.entry_point or doc.entry_point
    doc.set("charges", [])
    for c in tpl.charges:
        doc.append("charges", {k: c.get(k) for k in ("charge", "basis", "quantity", "rate", "allocate_by", "notes")})
    doc.save()
    return doc.name


def nikeon_unit_prices(cs):
    """What IPSOL pays NIKEON per unit: NIKEON's selling rate plus its freight
    (and other charges billed separately), spread by line value. Customs values
    the goods on this full CFR / CPT price, so the freight must be in it."""
    extra = flt(cs.get("total_freight_charged")) if cint(cs.get("charge_freight_separately")) else 0
    total = sum(flt(l.selling_amount) for l in cs.lines) or 0
    out = {}
    for line in cs.lines:
        share = (flt(line.selling_amount) / total) if total else (1 / len(cs.lines))
        out[line.name] = flt(line.selling_rate) + (extra * share / flt(line.qty) if flt(line.qty) else 0)
    return out


@frappe.whitelist()
def update_from_costing(sheet):
    """Re-read NIKEON's prices (with its freight) into an existing landed cost sheet;
    PCT codes, rates typed by hand and charges stay as they are."""
    ensure_setup()
    doc = _check("Landed Cost Sheet", sheet)
    if not doc.source_costing_sheet:
        frappe.throw("This sheet has no NIKEON costing sheet.")
    cs = frappe.get_doc("Costing Sheet", doc.source_costing_sheet)
    rates = nikeon_unit_prices(cs)
    by_item = {}
    for line in cs.lines:
        by_item.setdefault(line.item_code, []).append(rates[line.name])
    changed = 0
    for row in doc.lines:
        if by_item.get(row.item_code):
            new_rate = by_item[row.item_code].pop(0)
            if abs(flt(row.rate_foreign) - new_rate) > 1e-9:
                row.rate_foreign = new_rate
                changed += 1
    if cs.currency and cs.currency != doc.currency:
        doc.currency = cs.currency
    doc.save()
    return changed


@frappe.whitelist()
def from_costing(costing_sheet, opportunity=None):
    """NIKEON's approved costing -> IPSOL landed cost sheet: NIKEON's selling prices
    are IPSOL's CIF / CIP cost."""
    ensure_setup()
    cs = _check("Costing Sheet", costing_sheet, "read")
    if not opportunity and cs.opportunity:
        opportunity = frappe.db.get_value("Opportunity", cs.opportunity, "custom_linked_inquiry") \
            if frappe.get_meta("Opportunity").has_field("custom_linked_inquiry") else None
    existing = frappe.db.get_value("Landed Cost Sheet", {"source_costing_sheet": cs.name}, "name")
    if existing:
        return existing
    if not cs.lines:
        frappe.throw("The costing sheet has no lines.")
    basis = (cs.incoterm or "CIF").upper()
    basis = basis if basis in ("CIF", "CIP", "CFR", "CPT", "FOB", "EXW") else "CIF"
    mode = cs.shipment_mode if cs.shipment_mode in ("Sea", "Air", "Courier", "Road") else "Sea"
    doc = frappe.new_doc("Landed Cost Sheet")
    doc.update({"company": IPSOL, "opportunity": opportunity or None, "source_costing_sheet": cs.name,
                "price_basis": basis, "shipment_mode": mode, "currency": cs.currency})
    rates = nikeon_unit_prices(cs)
    for line in cs.lines:
        doc.append("lines", {"item_code": line.item_code, "description": line.description, "qty": line.qty,
                             "uom": line.uom, "rate_foreign": rates[line.name]})
    tpl = frappe.db.get_value("Landed Cost Template", {"shipment_mode": mode}, "name")
    if tpl:
        doc.template = tpl
        for c in frappe.get_doc("Landed Cost Template", tpl).charges:
            doc.append("charges", {k: c.get(k) for k in ("charge", "basis", "quantity", "rate", "allocate_by",
                                                         "notes")})
    doc.insert()
    return doc.name


def _gst_account(company):
    """The GST account of the company's 'Pakistan Tax' sales template (what the team
    uses on quotations and invoices), else the usual output tax accounts."""
    abbr = frappe.get_cached_value("Company", company, "abbr")
    template = frappe.db.get_value("Sales Taxes and Charges Template",
                                   {"company": company, "name": ["like", "Pakistan Tax%"], "disabled": 0}, "name")
    if template:
        account = frappe.db.get_value("Sales Taxes and Charges", {"parent": template,
                                      "parenttype": "Sales Taxes and Charges Template"}, "account_head")
        if account:
            return account
    for name in (f"GST - {abbr}", f"Output VAT / Sales Tax Payable - {abbr}", f"Sales Tax Payable - {abbr}"):
        if frappe.db.exists("Account", name):
            return name
    return frappe.db.get_value("Account", {"company": company, "account_type": "Tax", "is_group": 0,
                                           "root_type": "Liability"}, "name")


def _gst_rate_on_account(account, rate):
    """The output sales tax account carries the GST rate, so ERPNext never resets
    a quotation's GST line to 0."""
    values = frappe.db.get_value("Account", account, ["tax_rate", "account_type"], as_dict=True) or {}
    update = {}
    if not flt(values.get("tax_rate")):
        update["tax_rate"] = rate
    if not values.get("account_type"):
        update["account_type"] = "Tax"
    if update:
        frappe.db.set_value("Account", account, update)


@frappe.whitelist()
def make_quotation(sheet):
    """PKR quotation: item prices delivered excl. GST, GST 18%, total incl. GST."""
    doc = _check("Landed Cost Sheet", sheet)
    if doc.quotation and frappe.db.exists("Quotation", {"name": doc.quotation, "docstatus": ["<", 2]}):
        return doc.quotation
    if not doc.opportunity:
        frappe.throw("Select the IPSOL Opportunity of this case first.")
    if not (doc.margin_status or "").startswith("OK"):
        frappe.throw(f"{doc.margin_status}: raise the margin before quoting.")
    missing = unchecked_codes(doc)
    if missing and cint(settings().require_rd_check):
        frappe.throw(f"{missing}. Check the regulatory duty of these PCT codes in the current SRO and tick "
                     "'RD checked' on each PCT code, then quote.")
    from erpnext.crm.doctype.opportunity.opportunity import make_quotation as erp_make_quotation

    qtn = erp_make_quotation(doc.opportunity)
    qtn.update({"company": doc.company, "currency": "PKR", "conversion_rate": 1, "price_list_currency": "PKR",
                "plc_conversion_rate": 1, "ignore_pricing_rule": 1, "custom_landed_cost_sheet": doc.name,
                "custom_freight_amount": 0})
    if frappe.db.exists("Incoterm", "DAP"):
        qtn.incoterm = "DAP"
        qtn.named_place = "Customer's site"
    qtn.set("items", [])
    for line in doc.lines:
        qtn.append("items", {"item_code": line.item_code, "qty": line.qty, "uom": line.uom,
                             "description": line.description, "rate": line.selling_rate,
                             "price_list_rate": line.selling_rate})
    qtn.set("taxes", [])
    account = _gst_account(doc.company)
    gst = flt(settings().customer_gst)
    if account:
        _gst_rate_on_account(account, gst)
        qtn.append("taxes", {"charge_type": "On Net Total", "account_head": account, "rate": gst,
                             "description": f"GST {gst:g}%"})
    qtn.insert()
    if account and any(flt(t.rate) != gst for t in qtn.taxes if t.account_head == account):
        # ERPNext copied the account's own rate over ours: put 18% back
        for t in qtn.taxes:
            if t.account_head == account:
                t.rate = gst
        qtn.save()
    doc.db_set("quotation", qtn.name)
    return qtn.name


# ---------------------------------------------------------------- HS codes
def _upsert(code, values):
    name = _norm_code(code)
    if not name:
        return False
    if frappe.db.exists("PCT Code", name):
        doc = frappe.get_doc("PCT Code", name)
        changed = False
        for key, value in values.items():
            if value not in (None, "") and doc.get(key) != value:
                doc.set(key, value)
                changed = True
        if changed:
            doc.save(ignore_permissions=True)
        return changed
    doc = frappe.get_doc(dict({"doctype": "PCT Code", "hs_code": name, "chapter": name[:2]},
                              **{k: v for k, v in values.items() if v not in (None, "")}))
    doc.insert(ignore_permissions=True)
    return True


@frappe.whitelist()
def load_hs_codes():
    frappe.only_for(("System Manager", "Accounts Manager"))
    frappe.enqueue("ipsol_comms.services.landed_cost._load_hs_codes", queue="long", timeout=3600)
    return "started"


def _load_hs_codes():
    import requests

    s = frappe.get_doc("Landed Cost Settings")
    token = s.get_password("di_token", raise_exception=False)
    if not token:
        s.db_set("last_result", "No Digital Invoicing token saved.")
        return
    try:
        resp = requests.get(s.di_hs_url or "https://gw.fbr.gov.pk/pdi/v1/itemdesccode",
                            headers={"Authorization": f"Bearer {token}"}, timeout=120)
        resp.raise_for_status()
        rows = hs_rows(resp.json())
    except Exception as e:
        frappe.log_error(title="IPSOL Comms: FBR HS code list failed")
        s.db_set("last_result", f"FBR HS code list failed: {str(e)[:300]}")
        return
    added = 0
    for code, desc in rows:
        added += 1 if _upsert(code, {"description": desc, "source": "FBR Digital Invoicing"}) else 0
    frappe.db.commit()
    s.db_set("last_result", f"{nowdate()}: {len(rows)} HS codes from FBR, {added} added or updated.")


@frappe.whitelist()
def import_rates():
    frappe.only_for(("System Manager", "Accounts Manager"))
    s = frappe.get_doc("Landed Cost Settings")
    if not s.rates_file:
        frappe.throw("Attach the duty rates file first.")
    content = frappe.get_doc("File", {"file_url": s.rates_file}).get_content()
    if s.rates_file.lower().endswith(".csv"):
        text = content.decode("utf-8-sig") if isinstance(content, bytes) else content
        table = list(csv.reader(io.StringIO(text)))
    else:
        from openpyxl import load_workbook

        ws = load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
        table = [list(r) for r in ws.iter_rows(values_only=True)]
    rows = rate_rows(table)
    changed = 0
    for rec in rows:
        code = rec.pop("hs")
        rec["source"] = "Rates file"
        changed += 1 if _upsert(code, rec) else 0
    msg = f"{nowdate()}: {len(rows)} rows in the rates file, {changed} PCT codes added or updated."
    s.db_set("last_result", msg)
    return msg


PCT_FIELDS_FROM_TARIFF = ("customs_duty", "description", "fiscal_year", "source")


@frappe.whitelist()
def load_tariff():
    frappe.only_for(("System Manager", "Accounts Manager"))
    frappe.enqueue("ipsol_comms.services.landed_cost._load_tariff", queue="long", timeout=5400)
    return "started"


def _load_tariff():
    """Customs duty and description of every PCT code from FBR's Customs Tariff PDF.
    Regulatory duty is not touched: it is checked per code against the SRO."""
    import requests
    from pypdf import PdfReader

    s = frappe.get_doc("Landed Cost Settings")
    try:
        resp = requests.get(s.tariff_url, timeout=300)
        resp.raise_for_status()
        reader = PdfReader(io.BytesIO(resp.content))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
        rows = parse_tariff_text(text)
    except Exception as e:
        frappe.log_error(title="IPSOL Comms: Customs Tariff load failed")
        s.db_set("last_result", f"Customs Tariff load failed: {str(e)[:300]}")
        return
    changed = 0
    for i, (code, desc, cd) in enumerate(rows):
        changed += 1 if _upsert(code, {"customs_duty": cd, "description": desc, "fiscal_year": s.tariff_year,
                                       "source": f"Customs Tariff {s.tariff_year}"}) else 0
        if i % 500 == 0:
            frappe.db.commit()
    frappe.db.commit()
    s.db_set("last_result", f"{nowdate()}: {len(rows)} tariff lines read from the Customs Tariff "
                            f"{s.tariff_year}, {changed} PCT codes added or updated. Regulatory duty: check per code.")


def pct_before_save(doc, method=None):
    if doc.has_value_changed("rd_checked") and cint(doc.rd_checked):
        doc.rd_checked_on = nowdate()


# ------------------------------------------------------ inter-company link
def _internal_customer(represents, at_company):
    rows = frappe.get_all("Customer", filters={"is_internal_customer": 1, "represents_company": represents,
                                               "disabled": 0}, pluck="name")
    for name in rows:
        allowed = frappe.get_all("Allowed To Transact With", filters={"parent": name, "parenttype": "Customer"},
                                 pluck="company")
        if not allowed or at_company in allowed:
            return name
    return rows[0] if rows else None


@frappe.whitelist()
def source_via_nikeon(opportunity):
    """IPSOL inquiry to be imported through NIKEON: NIKEON gets its own inquiry
    (customer = IPSOL) with the same items, linked both ways."""
    ensure_setup()
    opp = _check("Opportunity", opportunity)
    if opp.get("custom_linked_inquiry") and frappe.db.exists("Opportunity", opp.custom_linked_inquiry):
        return opp.custom_linked_inquiry
    nikeon = frappe.db.get_value("Company", {"abbr": "NGT"}, "name")
    if not nikeon or opp.company == nikeon:
        frappe.throw("Use this on an IPSOL inquiry.")
    customer = _internal_customer(opp.company, nikeon)
    if not customer:
        frappe.throw("No internal customer for IPSOL at NIKEON. Create one (Customer: Is Internal Customer, "
                     "Represents Company = IPSOL) and try again.")
    new = frappe.new_doc("Opportunity")
    new.update({"opportunity_from": "Customer", "party_name": customer, "company": nikeon,
                "currency": "USD", "conversion_rate": 1, "transaction_date": nowdate(),
                "custom_linked_inquiry": opp.name,
                "title": f"IPSOL {opp.get('custom_case_no') or opp.name}: {opp.customer_name or opp.party_name}"})
    if new.meta.has_field("custom_customer_rfq_number"):
        new.custom_customer_rfq_number = opp.get("custom_case_no") or opp.name
    for field in ("custom_customer_quotation_deadline", "custom_shipment_mode", "custom_incoterm"):
        if new.meta.has_field(field) and opp.get(field):
            new.set(field, opp.get(field))
    for item in opp.items:
        row = {k: item.get(k) for k in ("item_code", "item_name", "qty", "uom", "description", "item_group",
                                        "brand") if item.get(k) is not None}
        row.update({"rate": flt(item.get("rate")), "base_rate": flt(item.get("base_rate")),
                    "amount": flt(item.get("amount")), "base_amount": flt(item.get("base_amount"))})
        new.append("items", row)
    # NIKEON prices come later from its suppliers; required fields of the
    # customer inquiry (deadline, rates) must not stop the inter-company copy
    new.flags.ignore_mandatory = True
    new.insert()
    opp.db_set("custom_linked_inquiry", new.name)
    if opp.meta.has_field("custom_source_via_nikeon"):
        opp.db_set("custom_source_via_nikeon", 1)
    frappe.get_doc({"doctype": "Comment", "comment_type": "Comment", "reference_doctype": "Opportunity",
                    "reference_name": opp.name,
                    "content": f"Sourcing through NIKEON: inquiry {new.name} created."}).insert(ignore_permissions=True)
    return new.name


# ------------------------------------------------------- estimate vs actual
def _actuals(company, case_no):
    rows = frappe.db.sql("""select acc.root_type, sum(gle.debit) d, sum(gle.credit) c
        from `tabGL Entry` gle join `tabAccount` acc on acc.name = gle.account
        where gle.company=%s and gle.trade_file=%s and gle.is_cancelled=0
          and acc.root_type in ('Income', 'Expense') group by acc.root_type""", (company, case_no), as_dict=True)
    sales = sum(flt(r.c) - flt(r.d) for r in rows if r.root_type == "Income")
    cost = sum(flt(r.d) - flt(r.c) for r in rows if r.root_type == "Expense")
    return sales, cost


def update_actuals(doc):
    if not doc.case_no or not frappe.get_meta("GL Entry").has_field("trade_file"):
        return False
    sales, cost = _actuals(doc.company, doc.case_no)
    values = {"actual_sales": sales, "actual_cost": cost, "actual_margin": sales - cost,
              "actual_margin_percent": (sales - cost) / cost * 100 if cost else 0,
              "cost_variance": cost - flt(doc.landed_cost) if cost else 0, "actuals_on": now_datetime()}
    doc.db_set(values, update_modified=False)
    return True


@frappe.whitelist()
def refresh_actuals(sheet):
    doc = _check("Landed Cost Sheet", sheet, "read")
    if not update_actuals(doc):
        frappe.throw("Set the IPSOL Opportunity (case number) on this sheet first.")
    return True


def daily_actuals():
    for name in frappe.get_all("Landed Cost Sheet", filters={"case_no": ["is", "set"], "quotation": ["is", "set"]},
                               pluck="name", limit=500):
        try:
            update_actuals(frappe.get_doc("Landed Cost Sheet", name))
        except Exception:
            frappe.log_error(title=f"IPSOL Comms: landed cost actuals {name}")


# ------------------------------------------ RFQ made for NIKEON on an IPSOL case
def _nikeon_inquiry_for(opportunity):
    """The NIKEON inquiry linked to an IPSOL inquiry, created when missing."""
    ensure_setup()
    linked = frappe.db.get_value("Opportunity", opportunity, "custom_linked_inquiry")
    if linked and frappe.db.exists("Opportunity", linked):
        return linked
    return source_via_nikeon(opportunity)


def _case_of(opportunity):
    case_no = frappe.db.get_value("Opportunity", opportunity, "custom_case_no")
    if not case_no:
        from ipsol_comms.services.cases import ensure_trade_file

        ensure_trade_file(frappe.get_doc("Opportunity", opportunity))
        case_no = frappe.db.get_value("Opportunity", opportunity, "custom_case_no")
    return case_no


def wrong_side(doc):
    """IPSOL inquiry, RFQ for NIKEON: returns the IPSOL inquiry, else None."""
    if not doc.get("opportunity") or not doc.get("company"):
        return None
    opp_company = frappe.db.get_value("Opportunity", doc.opportunity, "company")
    nikeon = frappe.db.get_value("Company", {"abbr": "NGT"}, "name")
    if opp_company and opp_company != doc.company and doc.company == nikeon:
        return doc.opportunity
    return None


def route_rfq(doc, method=None):
    """RFQ before_validate: a draft RFQ for NIKEON made on an IPSOL inquiry moves to
    the linked NIKEON inquiry (created when missing) and its own case number."""
    if doc.docstatus != 0:
        return
    ipsol_opp = wrong_side(doc)
    if not ipsol_opp:
        return
    target = _nikeon_inquiry_for(ipsol_opp)
    doc.opportunity = target
    case_no = _case_of(target)
    if doc.meta.has_field("trade_file"):
        doc.trade_file = case_no
        for row in doc.items:
            if row.meta.has_field("trade_file"):
                row.trade_file = case_no
    frappe.msgprint(f"This RFQ is for NIKEON, so it now belongs to NIKEON inquiry {target} (case {case_no}), "
                    f"linked to IPSOL inquiry {ipsol_opp}.", alert=True, indicator="blue")


def _relink_rfq(doc, target, note):
    """Point an RFQ (draft or submitted) and its draft supplier quotations at another
    inquiry and its case number."""
    case_no = _case_of(target)
    doc.db_set("opportunity", target, update_modified=False)
    if doc.meta.has_field("trade_file"):
        doc.db_set("trade_file", case_no, update_modified=False)
        for row in doc.items:
            if row.meta.has_field("trade_file"):
                row.db_set("trade_file", case_no, update_modified=False)
    sqs = frappe.db.sql_list("""select distinct sq.name from `tabSupplier Quotation` sq
        join `tabSupplier Quotation Item` i on i.parent = sq.name
        where i.request_for_quotation = %s and sq.docstatus = 0""", doc.name)
    for name in sqs:
        sq = frappe.get_doc("Supplier Quotation", name)
        if sq.meta.has_field("opportunity"):
            sq.db_set("opportunity", target, update_modified=False)
        if sq.meta.has_field("trade_file"):
            sq.db_set("trade_file", case_no, update_modified=False)
            for row in sq.items:
                if row.meta.has_field("trade_file"):
                    row.db_set("trade_file", case_no, update_modified=False)
    frappe.get_doc({"doctype": "Comment", "comment_type": "Comment", "reference_doctype": "Request for Quotation",
                    "reference_name": doc.name, "content": note.format(target=target, case_no=case_no)
                    }).insert(ignore_permissions=True)
    try:
        from ipsol_comms.services.cases import recompute
        recompute(target, source=("Request for Quotation", doc.name))
    except Exception:
        pass
    return {"opportunity": target, "case_no": case_no}


@frappe.whitelist()
def link_rfq_to_opportunity(rfq, opportunity):
    """Link any RFQ to an inquiry of the same company (case number follows)."""
    doc = _check("Request for Quotation", rfq)
    opp = _check("Opportunity", opportunity, "read")
    if opp.company != doc.company:
        if wrong_side(frappe._dict(opportunity=opportunity, company=doc.company)):
            return move_rfq_to_nikeon(rfq, opportunity)
        frappe.throw(f"The RFQ is for {doc.company} but {opportunity} belongs to {opp.company}. "
                     "Pick an inquiry of the same company.")
    if doc.opportunity == opportunity:
        return {"opportunity": opportunity, "case_no": _case_of(opportunity)}
    old = doc.opportunity or "no inquiry"
    return _relink_rfq(doc, opportunity, f"Linked by hand: moved from {old} to inquiry {{target}} (case {{case_no}}).")


@frappe.whitelist()
def move_rfq_to_nikeon(rfq, ipsol_opportunity=None):
    """A NIKEON RFQ on an IPSOL inquiry moves to the linked NIKEON inquiry (created
    when missing); also for RFQs already submitted, with their draft offers."""
    ensure_setup()
    doc = _check("Request for Quotation", rfq)
    ipsol_opp = ipsol_opportunity or wrong_side(doc)
    if not ipsol_opp:
        return None
    target = _nikeon_inquiry_for(ipsol_opp)
    return _relink_rfq(doc, target, f"Moved from IPSOL inquiry {ipsol_opp} to NIKEON inquiry {{target}} (case {{case_no}}).")


# ------------------------------------------------- regulatory duty, all codes
RD_SELF_TEST = ("8481.3010", "3917.3990")   # known to be in SRO 1064(I)/2026


@frappe.whitelist()
def check_rd_all():
    frappe.only_for(("System Manager", "Accounts Manager"))
    frappe.enqueue("ipsol_comms.services.landed_cost._check_rd_all", queue="long", timeout=5400)
    return "started"


def _check_rd_all():
    """Every PCT code not yet checked: not in the RD SRO -> RD 0% and ticked;
    possibly in it -> left for a person, with a note. Stops without changing
    anything if the PDF text does not show codes known to be listed."""
    import requests
    from pypdf import PdfReader

    s = frappe.get_doc("Landed Cost Settings")
    url = s.get("rd_sro_url") or "https://download1.fbr.gov.pk/SROs/202663017637155381064-2026.pdf"
    try:
        resp = requests.get(url, timeout=300)
        resp.raise_for_status()
        reader = PdfReader(io.BytesIO(resp.content))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as e:
        frappe.log_error(title="IPSOL Comms: RD SRO read failed")
        s.db_set("last_result", f"RD check failed, nothing changed: {str(e)[:300]}")
        return
    missing = [c for c in RD_SELF_TEST if not rd_listed(c, text)]
    if missing or len(text) < 20000:
        s.db_set("last_result", "RD check stopped, nothing changed: the SRO text could not be read reliably "
                                f"(not found: {', '.join(missing) or 'too little text'}). Check codes by hand.")
        return
    today = nowdate()
    codes = frappe.get_all("PCT Code", filters={"rd_checked": 0}, pluck="name", limit_page_length=0)
    ticked = flagged = 0
    for i, code in enumerate(codes):
        if rd_listed(code, text):
            frappe.db.set_value("PCT Code", code, "sro_reference",
                                "Possibly listed in RD SRO 1064(I)/2026: enter the RD % and tick 'RD checked'.",
                                update_modified=False)
            flagged += 1
        else:
            frappe.db.set_value("PCT Code", code, {
                "regulatory_duty": 0, "rd_checked": 1, "rd_checked_on": today,
                "sro_reference": f"RD checked {today}: not listed in SRO 1064(I)/2026 (automatic check)"},
                update_modified=False)
            ticked += 1
        if i % 500 == 0:
            frappe.db.commit()
    frappe.db.commit()
    s.db_set("last_result", f"{today}: RD check: {ticked} PCT codes not in the RD SRO, ticked with RD 0%; "
                            f"{flagged} possibly listed, left for a person (filter PCT Code by 'RD checked' = No).")
