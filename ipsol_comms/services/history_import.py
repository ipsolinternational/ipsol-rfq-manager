"""Import the case-wise history workbook into the books.

Reads the .xlsx downloaded from the 'Case-wise Financial Records' sheet, checks
every row, then makes one Journal Entry per event (sale, supplier cost, payment,
expense, share capital) in the right company, tagged with the case (Trade File),
against the chart of accounts. Rows imported before are skipped."""

import io

import frappe
from frappe.utils import flt, getdate, nowdate

from ipsol_comms.services import history_logic as logic

SETTINGS = "IPSOL Accounting Import"
MARK = "[HIST {}]"


# ------------------------------------------------------------------ reading
def _workbook(file_url):
    from openpyxl import load_workbook
    content = frappe.get_doc("File", {"file_url": file_url}).get_content()
    wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    out = {}
    for ws in wb.worksheets:
        if ws.title in logic.SHEETS + logic.OPTIONAL_SHEETS:
            out[ws.title] = [list(r) for r in ws.iter_rows(values_only=True)]
    missing = [s for s in logic.SHEETS if s not in out]
    if missing:
        frappe.throw("The workbook is missing the sheets: " + ", ".join(missing))
    # dates as dates, whatever the cell held
    for table in out.values():
        for row in table[1:]:
            for i, v in enumerate(row):
                if hasattr(v, "date") and not isinstance(v, str):
                    row[i] = v.date() if hasattr(v, "hour") else v
    return out


def _companies():
    return {c.name: c.default_currency for c in frappe.get_all("Company", fields=["name", "default_currency"])}


def _rate(currency, company_currency, date):
    from erpnext.setup.utils import get_exchange_rate
    value = flt(get_exchange_rate(currency, company_currency, getdate(date)))
    if not value:
        frappe.throw(f"No exchange rate {currency} to {company_currency} on {date}. "
                     f"Add it in Currency Exchange or write the Exchange Rate on the case.")
    return value


def _plan(file_url):
    workbook = _workbook(file_url)
    known = {t.name: t.company for t in frappe.get_all("Trade File", fields=["name", "company"])}
    for book in workbook.values():   # normalise dates written as text
        for row in book[1:]:
            for i, v in enumerate(row):
                if isinstance(v, str) and len(v) == 10 and v[4] == "-" and v[7] == "-":
                    try:
                        row[i] = getdate(v)
                    except Exception:
                        pass
    from ipsol_comms.services.accounting import EXPENSE_TYPES
    kinds = {name: spec[1] for name, spec in EXPENSE_TYPES.items()}
    return logic.build(workbook, _companies(), known, _rate, getdate(nowdate()), expense_kinds=kinds)


# ------------------------------------------------------------------ accounts
def _abbr(company):
    return frappe.get_cached_value("Company", company, "abbr")


def _ensure_account(company, name, parent, root_type=None, account_type=None):
    full = f"{name} - {_abbr(company)}"
    if frappe.db.exists("Account", full):
        return full
    if not parent:
        frappe.throw(f"Cannot find where to put the account {full}.")
    acc = frappe.get_doc({"doctype": "Account", "account_name": name, "company": company, "parent_account": parent,
                          "is_group": 0, "account_type": account_type or "",
                          "account_currency": frappe.get_cached_value("Company", company, "default_currency")})
    acc.flags.ignore_permissions = True
    acc.insert()
    return acc.name


def _group_of(account):
    return frappe.db.get_value("Account", account, "parent_account") if account else None


class Accounts:
    def __init__(self, partners):
        self.partners = partners
        self.cache = {}

    def get(self, company, key):
        ck = (company, key)
        if ck not in self.cache:
            self.cache[ck] = self._resolve(company, key)
        return self.cache[ck]

    def _resolve(self, company, key):
        from ipsol_comms.services.accounting import EXPENSE_TYPES, _account, expense_account
        co = frappe.get_cached_doc("Company", company)
        abbr = co.abbr
        kind = key[0]
        if kind == "income":
            if key[1] == logic.INDENT:
                acc = frappe.db.get_value("Account", {"company": company, "is_group": 0, "root_type": "Income",
                                                      "account_name": ["like", "%Commission%"]}, "name")
                if acc:
                    return acc
            return co.default_income_account
        if kind == "cogs":
            return _account(company, "Trading Purchases / COGS - Direct Delivery") or \
                co.default_expense_account or f"Cost of Goods Sold - {abbr}"
        if kind == "output_tax":
            return frappe.db.get_value("Account", f"Output VAT / Sales Tax Payable - {abbr}", "name") or \
                frappe.throw(f"Account 'Output VAT / Sales Tax Payable - {abbr}' is missing.")
        if kind == "customer_balance":
            return _ensure_account(company, "Historical Customer Balances",
                                   _group_of(co.default_receivable_account))
        if kind == "supplier_balance":
            return _ensure_account(company, "Historical Supplier Balances", _group_of(co.default_payable_account))
        if kind == "capital":
            return frappe.db.get_value("Account", f"Capital Stock - {abbr}", "name") or \
                frappe.throw(f"Account 'Capital Stock - {abbr}' is missing.")
        if kind == "dividends":
            return frappe.db.get_value("Account", f"Dividends Paid - {abbr}", "name") or \
                frappe.throw(f"Account 'Dividends Paid - {abbr}' is missing.")
        if kind == "expense":
            if key[1] not in EXPENSE_TYPES:
                frappe.throw(f"Unknown Expense Type '{key[1]}'.")
            return expense_account(company, key[1]) or frappe.throw(
                f"No account for '{key[1]}' in {company} and no expense group to add it under.")
        if kind == "source":
            through, currency = key[1], key[2]
            if through.startswith("Partner"):
                name = self.partners[(company, through)]
                loans = frappe.db.get_value("Account", f"Unsecured Loans - {abbr}", "parent_account") or \
                    frappe.db.get_value("Account", {"company": company, "is_group": 1, "root_type": "Liability",
                                                    "account_name": ["like", "%Loan%"]}, "name")
                return _ensure_account(company, f"Director Loan - {name}", loans)
            if through == "Cash":
                return co.default_cash_account or frappe.db.get_value(
                    "Account", {"company": company, "account_type": "Cash", "is_group": 0}, "name")
            bank = frappe.db.get_value("Account", {"company": company, "account_type": "Bank", "is_group": 0,
                                                   "account_currency": currency, "disabled": 0}, "name")
            return bank or co.default_bank_account or frappe.db.get_value(
                "Account", {"company": company, "account_type": "Bank", "is_group": 0,
                            "account_currency": co.default_currency, "disabled": 0}, "name")
        frappe.throw(f"Unknown account key {key}")


# ------------------------------------------------------------------ posting
def _already(key):
    return frappe.db.get_value("Journal Entry", {"user_remark": ["like", f"%{MARK.format(key)}%"],
                                                 "docstatus": ["<", 2]}, "name")


def _journal(entry, accounts, submit):
    from erpnext.setup.utils import get_exchange_rate
    from ipsol_comms.services.accounting import _cost_center
    company = entry["company"]
    base_cur = frappe.get_cached_value("Company", company, "default_currency")
    je = frappe.new_doc("Journal Entry")
    je.voucher_type = "Journal Entry"
    je.company = company
    je.posting_date = getdate(entry["date"])
    je.user_remark = f"{entry['title']} {MARK.format(entry['key'])}"
    has_dim = frappe.get_meta("Journal Entry Account").has_field("trade_file")
    for line in entry["lines"]:
        account = accounts.get(company, line["key"])
        acc_cur = frappe.get_cached_value("Account", account, "account_currency") or base_cur
        base = line["debit"] or line["credit"]
        if acc_cur == base_cur:
            rate, in_acc = 1.0, base
        else:
            je.multi_currency = 1
            if line.get("currency") == acc_cur and line.get("amount"):
                in_acc = line["amount"]
                rate = base / in_acc if in_acc else 1.0
            else:
                rate = flt(get_exchange_rate(acc_cur, base_cur, je.posting_date)) or 1.0
                in_acc = base / rate
        row = {"account": account, "exchange_rate": rate,
               "debit_in_account_currency": in_acc if line["debit"] else 0,
               "credit_in_account_currency": in_acc if line["credit"] else 0,
               "debit": line["debit"], "credit": line["credit"]}
        if line.get("cost_center"):
            row["cost_center"] = _cost_center(company, line["cost_center"])
        if has_dim and line.get("case"):
            row["trade_file"] = line["case"]
        je.append("accounts", row)
    je.flags.ignore_permissions = True
    je.insert()
    if submit:
        je.submit()
    return je.name


def _ensure_cases(cases):
    made = 0
    for no, c in cases.items():
        if frappe.db.exists("Trade File", no):
            continue
        frappe.get_doc({"doctype": "Trade File", "case_no": no, "company": logic._text(c.get("Company")),
                        "customer_name": logic._text(c.get("Customer")),
                        "case_status": logic._text(c.get("Status")) or "Closed - Paid",
                        "opened_on": getdate(c.get("PO Date") or c.get("Invoice Date") or nowdate())
                        }).insert(ignore_permissions=True)
        made += 1
    return made


def _summary(plan, extra=""):
    by_company = {}
    for e in plan.entries:
        by_company.setdefault(e["company"], 0)
        by_company[e["company"]] += 1
    lines = [f"{nowdate()}: {len(plan.entries)} journal entries planned "
             + ", ".join(f"{k}: {v}" for k, v in by_company.items()), f"{len(plan.errors)} rows to fix"]
    lines += plan.errors[:60]
    if len(plan.errors) > 60:
        lines.append(f"... and {len(plan.errors) - 60} more")
    if extra:
        lines.insert(1, extra)
    return "\n".join(lines)


@frappe.whitelist()
def check():
    frappe.only_for(("System Manager", "Accounts Manager"))
    doc = frappe.get_single(SETTINGS)
    if not doc.import_file:
        frappe.throw("Attach the workbook first.")
    plan, partners, cases = _plan(doc.import_file)
    new = sum(1 for e in plan.entries if not _already(e["key"]))
    text = _summary(plan, f"{new} of them are new (the rest were imported before); "
                          f"{sum(1 for c in cases if not frappe.db.exists('Trade File', c))} new case numbers")
    frappe.db.set_single_value(SETTINGS, "last_result", text)
    return {"text": text, "errors": len(plan.errors), "entries": len(plan.entries), "new": new}


@frappe.whitelist(methods=["POST"])
def run():
    frappe.only_for(("System Manager", "Accounts Manager"))
    doc = frappe.get_single(SETTINGS)
    if not doc.import_file:
        frappe.throw("Attach the workbook first.")
    plan, partners, cases = _plan(doc.import_file)
    if plan.errors:
        text = _summary(plan, "Nothing imported: fix these rows first, then import again.")
        frappe.db.set_single_value(SETTINGS, "last_result", text)
        return {"text": text, "made": 0}
    new_cases = _ensure_cases(cases)
    accounts = Accounts(partners)
    made, skipped, failed = [], 0, []
    for entry in sorted(plan.entries, key=lambda e: (str(e["date"]), e["sheet"], e["row"])):
        if _already(entry["key"]):
            skipped += 1
            continue
        try:
            made.append(_journal(entry, accounts, frappe.utils.cint(doc.submit_entries)))
            frappe.db.commit()
        except Exception as exc:
            frappe.db.rollback()
            failed.append(f"{entry['sheet']} row {entry['row']}: {str(exc)[:160]}")
    text = (f"{nowdate()}: {len(made)} journal entries made "
            f"({'submitted' if frappe.utils.cint(doc.submit_entries) else 'as drafts'}), {skipped} skipped "
            f"(imported before), {new_cases} new case numbers, {len(failed)} failed")
    if failed:
        text += "\n" + "\n".join(failed[:60])
    frappe.db.set_single_value(SETTINGS, "last_result", text)
    return {"text": text, "made": len(made), "failed": len(failed)}
