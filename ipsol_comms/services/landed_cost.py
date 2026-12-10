"""IPSOL landed cost in PKR for goods bought from NIKEON (or any foreign supplier):
duties and taxes from the PCT code, local charges from a template, IPSOL margin,
and the PKR quotation with GST."""

import csv
import io
import json

import frappe
from frappe.utils import cint, flt, nowdate

from ipsol_comms.services import landed_logic as logic
from ipsol_comms.services.landed_logic import _norm_code, hs_rows, parse_slabs, rate_rows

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


def settings():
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
    doc.rates_snapshot = json.dumps({"date": nowdate(), "bank_rate": doc.bank_rate,
                                     "rate_used": round(totals["effective_rate"], 4),
                                     "it": params["it_rates"], "acd_slabs": params["acd_slabs"],
                                     "sales_tax": s.sales_tax, "vat": s.value_addition_tax,
                                     "lines": [{"pct": r.pct_code, "cd": r.customs_duty,
                                                "acd": r.additional_customs_duty, "rd": r.regulatory_duty,
                                                "fed": r.federal_excise_duty} for r in doc.lines]})


# ------------------------------------------------------------------ actions
def _check(doctype, name, perm="write"):
    doc = frappe.get_doc(doctype, name)
    if not frappe.has_permission(doctype, perm, doc=doc):
        frappe.throw("Not permitted", frappe.PermissionError)
    return doc


@frappe.whitelist()
def apply_template(sheet, template):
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


@frappe.whitelist()
def from_costing(costing_sheet, opportunity=None):
    """NIKEON's approved costing -> IPSOL landed cost sheet: NIKEON's selling prices
    are IPSOL's CIF / CIP cost."""
    cs = _check("Costing Sheet", costing_sheet, "read")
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
    for line in cs.lines:
        doc.append("lines", {"item_code": line.item_code, "description": line.description, "qty": line.qty,
                             "uom": line.uom, "rate_foreign": line.selling_rate})
    tpl = frappe.db.get_value("Landed Cost Template", {"shipment_mode": mode}, "name")
    if tpl:
        doc.template = tpl
        for c in frappe.get_doc("Landed Cost Template", tpl).charges:
            doc.append("charges", {k: c.get(k) for k in ("charge", "basis", "quantity", "rate", "allocate_by",
                                                         "notes")})
    doc.insert()
    return doc.name


def _gst_account(company):
    abbr = frappe.get_cached_value("Company", company, "abbr")
    for name in (f"Output VAT / Sales Tax Payable - {abbr}", f"Sales Tax Payable - {abbr}"):
        if frappe.db.exists("Account", name):
            return name
    return frappe.db.get_value("Account", {"company": company, "account_type": "Tax", "is_group": 0,
                                           "root_type": "Liability"}, "name")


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
    if account:
        gst = flt(settings().customer_gst)
        qtn.append("taxes", {"charge_type": "On Net Total", "account_head": account, "rate": gst,
                             "description": f"GST {gst:g}%"})
    qtn.insert()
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
