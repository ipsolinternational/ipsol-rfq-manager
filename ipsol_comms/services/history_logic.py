"""Case-wise history workbook -> journal entry plans (no frappe import, unit-tested).

The workbook has the sheets Partners, Cases, Money In-Out, Case Expenses and
Company Expenses, with the headings of the IPSOL template. Each event becomes
one journal entry plan; account *keys* are resolved to real accounts later:

    ("income", case_type)        sales / commission income
    ("cogs",)                    cost of goods sold
    ("output_tax",)              sales tax / VAT payable
    ("customer_balance",)        what customers owe on old cases
    ("supplier_balance",)        what is owed to suppliers on old cases
    ("source", through, currency) Company Bank / Cash / Partner 1 / Partner 2
    ("expense", expense_type)    expense account of the type
    ("capital",)                 share capital
    ("dividends",)               dividends paid to partners
"""

import hashlib
import re

SHEETS = ("Partners", "Cases", "Money In-Out", "Case Expenses", "Company Expenses")
OPTIONAL_SHEETS = ("Partner Money",)
PARTNER_MONEY = ("Dividend Paid", "Repayment / Drawing to Partner", "Partner Money Paid In")
SOURCES = ("Company Bank", "Partner 1", "Partner 2", "Cash")
MONEY_TYPES = ("Customer Receipt", "Supplier Payment", "Commission Received", "Refund to Customer",
               "Refund from Supplier")
INDENT = "Indent (Commission)"


def _num(value):
    if value in (None, ""):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"[^\d.\-]", "", str(value))
    try:
        return float(text) if text not in ("", "-", ".") else 0.0
    except ValueError:
        return 0.0


def _text(value):
    return "" if value is None else str(value).strip()


def rows_by_header(table):
    """[[header…], [row…], …] -> list of dicts (blank rows dropped), with the
    spreadsheet row number in '_row'."""
    if not table:
        return []
    header = [_text(h) for h in table[0]]
    out = []
    for number, row in enumerate(table[1:], start=2):
        record = {h: (row[i] if i < len(row) else None) for i, h in enumerate(header) if h}
        if any(_text(v) for v in record.values()):
            record["_row"] = number
            out.append(record)
    return out


def row_key(sheet, record):
    """Stable fingerprint of one row: importing the same row twice is skipped."""
    parts = [sheet] + [f"{k}={_text(v)}" for k, v in sorted(record.items())
                       if k != "_row" and not k.endswith("(auto)")]
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]


class Plan:
    def __init__(self):
        self.entries = []
        self.errors = []

    def error(self, sheet, row, message):
        self.errors.append(f"{sheet} row {row}: {message}")


def _line(key, debit=0.0, credit=0.0, amount=None, currency=None, case=None, cost_center=None):
    return {"key": key, "debit": round(debit, 2), "credit": round(credit, 2),
            "amount": round(amount if amount is not None else (debit or credit), 2),
            "currency": currency, "case": case, "cost_center": cost_center}


def is_demo(record):
    """Example rows (Case No or Reference starting with DEMO) are never imported."""
    return any(_text(record.get(f)).upper().startswith("DEMO")
               for f in ("Case No", "Reference", "Notes"))


def case_cc(case_type):
    """Cost center kind of a case: Indenting for commission cases, else Trading."""
    return "indent" if case_type == INDENT else "case"


def build(workbook, companies, known_cases, rate, today, expense_kinds=None, known_case_types=None):
    """workbook: {sheet name: [[cells]]}. companies: {name: company currency}.
    known_cases: {case no: company} already in ERPNext. rate(cur, company_cur, date)
    -> exchange rate. expense_kinds: {expense type: admin/case/indent} (the
    cost center of each type; unknown types are refused when given).
    known_case_types: {case no: case type} for cases already in ERPNext.
    Returns a Plan whose entries are balanced in company currency."""
    plan = Plan()
    data = {name: [r for r in rows_by_header(workbook.get(name) or []) if not is_demo(r)]
            for name in SHEETS + OPTIONAL_SHEETS}
    cases = {}
    for c in data["Cases"]:
        no, company = _text(c.get("Case No")), _text(c.get("Company"))
        if not no:
            plan.error("Cases", c["_row"], "Case No is empty")
            continue
        if company not in companies:
            plan.error("Cases", c["_row"], f"pick the Company ({company or 'empty'})")
            continue
        if no in cases:
            plan.error("Cases", c["_row"], f"case {no} is listed twice")
            continue
        cases[no] = c

    def case_company(no):
        if no in cases:
            return _text(cases[no].get("Company"))
        return known_cases.get(no)

    def cc_of(no):
        kind = _text(cases[no].get("Case Type")) if no in cases else (known_case_types or {}).get(no, "")
        return case_cc(kind)

    def expense_cc(expense_type, no):
        kind = (expense_kinds or {}).get(expense_type, "admin")
        if no:   # a cost booked on a case follows the case (Trading or Indenting)
            return "indent" if kind == "indent" else cc_of(no)
        return kind

    def to_base(amount, currency, company, date, case=None):
        base_cur = companies[company]
        currency = currency or base_cur
        if currency == base_cur:
            return amount, 1.0
        if case and case in cases and _text(cases[case].get("Currency")) == currency and \
                _num(cases[case].get("Exchange Rate")):
            r = _num(cases[case].get("Exchange Rate"))
        else:
            r = rate(currency, base_cur, date)
        return amount * r, r

    def add(sheet, record, company, date, title, lines, case=None):
        debit = round(sum(l["debit"] for l in lines), 2)
        credit = round(sum(l["credit"] for l in lines), 2)
        diff = round(debit - credit, 2)
        if abs(diff) >= 0.01:   # rounding of converted amounts lands on the first line
            first = lines[0]
            if first["debit"]:
                first["debit"] = round(first["debit"] - diff, 2)
            else:
                first["credit"] = round(first["credit"] + diff, 2)
        plan.entries.append({"sheet": sheet, "row": record["_row"], "key": row_key(sheet, record),
                             "company": company, "date": date, "title": title, "case": case,
                             "lines": lines})

    # partners: names and share capital
    partners = {}
    for p in data["Partners"]:
        company, code, name = _text(p.get("Company")), _text(p.get("Partner Code")), _text(p.get("Partner"))
        if company not in companies or code not in ("Partner 1", "Partner 2"):
            continue
        if not name:
            plan.error("Partners", p["_row"], f"write the name of {code} of {company}")
            continue
        partners[(company, code)] = name
        paid = _num(p.get("Share Capital Paid In"))
        if paid:
            date = p.get("Date Paid In") or today
            add("Partners", p, company, date, f"Share capital paid in by {name}", [
                _line(("source", code, companies[company]), debit=paid, currency=companies[company]),
                _line(("capital",), credit=paid, currency=companies[company])])

    def source_ok(sheet, record, field, company):
        through = _text(record.get(field))
        if through not in SOURCES:
            plan.error(sheet, record["_row"], f"pick {field} (Company Bank, Partner 1, Partner 2 or Cash)")
            return None
        if through.startswith("Partner") and (company, through) not in partners:
            plan.error(sheet, record["_row"], f"write the name of {through} for {company} on the Partners sheet")
            return None
        return through

    # sales and supplier cost per case
    for no, c in cases.items():
        company = _text(c.get("Company"))
        cur = _text(c.get("Currency")) or companies[company]
        date = c.get("Invoice Date") or c.get("PO Date")
        if not date:
            plan.error("Cases", c["_row"], "write the Invoice Date (or PO Date)")
            continue
        sale, tax = _num(c.get("Sale Amount (excl. tax)")), _num(c.get("Sales Tax / VAT"))
        kind = _text(c.get("Case Type")) or "Trading"
        if sale or tax:
            b_sale, _ = to_base(sale, cur, company, date, no)
            b_tax, _ = to_base(tax, cur, company, date, no)
            lines = [_line(("customer_balance",), debit=b_sale + b_tax, case=no),
                     _line(("income", kind), credit=b_sale, case=no, cost_center=case_cc(kind))]
            if tax:
                lines.append(_line(("output_tax",), credit=b_tax, case=no))
            add("Cases", c, company, date, f"Case {no}: {'commission' if kind == INDENT else 'sale'} "
                                          f"{_text(c.get('Customer'))} {cur} {sale + tax:,.2f}", lines, no)
        cost = _num(c.get("Supplier Cost"))
        if cost and kind != INDENT:
            b_cost, _ = to_base(cost, cur, company, date, no)
            add("Cases", dict(c, _part="cost"), company, date,
                f"Case {no}: supplier cost {_text(c.get('Supplier'))} {cur} {cost:,.2f}", [
                    _line(("cogs",), debit=b_cost, case=no, cost_center="case"),
                    _line(("supplier_balance",), credit=b_cost, case=no)], no)

    # money in and out
    for m in data["Money In-Out"]:
        no, kind = _text(m.get("Case No")), _text(m.get("Type"))
        company = case_company(no)
        if not company:
            plan.error("Money In-Out", m["_row"], f"case {no or '(empty)'} is not on the Cases sheet or in ERPNext")
            continue
        if kind not in MONEY_TYPES:
            plan.error("Money In-Out", m["_row"], "pick the Type")
            continue
        through = source_ok("Money In-Out", m, "Through", company)
        date, amount, charges = m.get("Date"), _num(m.get("Amount")), _num(m.get("Bank Charges"))
        if not date or not amount:
            plan.error("Money In-Out", m["_row"], "write the Date and Amount")
            continue
        if not through:
            continue
        cur = _text(m.get("Currency")) or companies[company]
        b_amt, _ = to_base(amount, cur, company, date, no)
        b_chg, _ = to_base(charges, cur, company, date, no)
        src = ("source", through, cur)
        fee = ("expense", "Bank Charges - Domestic" if cur == "PKR" else "Bank Charges - International")
        party = _text(m.get("Party"))
        if kind in ("Customer Receipt", "Commission Received", "Refund from Supplier"):
            other = ("supplier_balance",) if kind == "Refund from Supplier" else ("customer_balance",)
            lines = [_line(src, debit=b_amt - b_chg, amount=amount - charges, currency=cur, case=no),
                     _line(other, credit=b_amt, case=no)]
            if charges:
                lines.append(_line(fee, debit=b_chg, case=no, cost_center=cc_of(no)))
        else:
            other = ("customer_balance",) if kind == "Refund to Customer" else ("supplier_balance",)
            lines = [_line(other, debit=b_amt, case=no),
                     _line(src, credit=b_amt + b_chg, amount=amount + charges, currency=cur, case=no)]
            if charges:
                lines.insert(1, _line(fee, debit=b_chg, case=no, cost_center=cc_of(no)))
        add("Money In-Out", m, company, date, f"Case {no}: {kind.lower()} {party} {cur} {amount:,.2f}",
            lines, no)

    # expenses of a case, then of the company
    for sheet in ("Case Expenses", "Company Expenses"):
        for e in data[sheet]:
            no = _text(e.get("Case No")) if sheet == "Case Expenses" else ""
            company = case_company(no) if no else _text(e.get("Company"))
            if sheet == "Case Expenses" and not company:
                plan.error(sheet, e["_row"], f"case {no or '(empty)'} is not on the Cases sheet or in ERPNext")
                continue
            if company not in companies:
                plan.error(sheet, e["_row"], "pick the Company")
                continue
            kind = _text(e.get("Expense Type"))
            if not kind:
                plan.error(sheet, e["_row"], "pick the Expense Type")
                continue
            if expense_kinds is not None and kind not in expense_kinds:
                plan.error(sheet, e["_row"], f"'{kind}' is not an Expense Type of the template")
                continue
            through = source_ok(sheet, e, "Paid By", company)
            date, amount = e.get("Date"), _num(e.get("Amount"))
            if not date or not amount:
                plan.error(sheet, e["_row"], "write the Date and Amount")
                continue
            if not through:
                continue
            cur = _text(e.get("Currency")) or companies[company]
            b_amt, _ = to_base(amount, cur, company, date, no or None)
            cc = expense_cc(kind, no)
            title = f"{'Case ' + no + ': ' if no else ''}{kind} {_text(e.get('Description'))} {cur} {amount:,.2f}"
            if b_amt >= 0:
                lines = [_line(("expense", kind), debit=b_amt, case=no or None, cost_center=cc),
                         _line(("source", through, cur), credit=b_amt, amount=amount, currency=cur, case=no or None)]
            else:   # a minus amount is money gained (e.g. an exchange gain), not spent
                lines = [_line(("source", through, cur), debit=-b_amt, amount=-amount, currency=cur, case=no or None),
                         _line(("expense", kind), credit=-b_amt, case=no or None, cost_center=cc)]
            add(sheet, e, company, date, title, lines, no or None)
    # dividends, repayments and money paid in by partners
    for p in data["Partner Money"]:
        company, code, kind = _text(p.get("Company")), _text(p.get("Partner Code")), _text(p.get("Type"))
        if company not in companies:
            plan.error("Partner Money", p["_row"], "pick the Company")
            continue
        if (company, code) not in partners:
            plan.error("Partner Money", p["_row"], f"pick the Partner Code and write that partner's name for {company}")
            continue
        if kind not in PARTNER_MONEY:
            plan.error("Partner Money", p["_row"], "pick the Type")
            continue
        through = _text(p.get("Through")) or "Company Bank"
        if through not in ("Company Bank", "Cash"):
            plan.error("Partner Money", p["_row"], "Through is Company Bank or Cash")
            continue
        date, amount = p.get("Date"), _num(p.get("Amount"))
        if not date or not amount:
            plan.error("Partner Money", p["_row"], "write the Date and Amount")
            continue
        cur = _text(p.get("Currency")) or companies[company]
        b_amt, _ = to_base(amount, cur, company, date)
        name = partners[(company, code)]
        src = _line(("source", through, cur), amount=amount, currency=cur)
        if kind == "Partner Money Paid In":
            src["debit"] = round(b_amt, 2)
            lines = [src, _line(("source", code, companies[company]), credit=b_amt)]
        else:
            src["credit"] = round(b_amt, 2)
            other = ("dividends",) if kind == "Dividend Paid" else ("source", code, companies[company])
            lines = [_line(other, debit=b_amt), src]
        add("Partner Money", p, company, date, f"{kind}: {name} {cur} {amount:,.2f}", lines)
    return plan, partners, cases
