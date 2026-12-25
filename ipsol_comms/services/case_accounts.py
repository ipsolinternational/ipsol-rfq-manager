"""Opportunity tab "Accounts & Profit": what the case earns and costs.

Booked figures come from the General Ledger, where every invoice, payment and
Expense Entry carries the case number (accounting dimension "Trade File"), so the
case profit and the company accounts are always the same numbers. Planned figures
come from the costing sheet / landed cost sheet; committed ones from open orders."""

import frappe
from frappe.utils import flt, nowdate

from ipsol_comms.services.common import safe_scope

CASE_COST_TYPES = None


def case_cost_types():
    from ipsol_comms.services.accounting import EXPENSE_TYPES
    return [t for t, v in EXPENSE_TYPES.items() if v[1] in ("case", "indent")] + \
           [t for t in ("Bank Charges - Domestic", "Bank Charges - International", "LC / Trade Finance Charges",
                        "SWIFT / Correspondent Charges", "Foreign Exchange Loss / Gain") if t in EXPENSE_TYPES]


def deal_currency(company, sales_orders, opportunity_currency=None):
    """(currency, rate) the case is traded in: its own company's Sales Order currency (else the inquiry's),
    and the rate to the company currency (1 deal unit = rate company units). Pure."""
    own = [s for s in sales_orders if s.get("company") == company and s.get("docstatus") == 1] or \
          [s for s in sales_orders if s.get("company") == company]
    if own:
        return own[0].get("currency"), flt(own[0].get("conversion_rate")) or 0
    return opportunity_currency, 0


def to_deal(row, deal, rate):
    """One ledger amount (debit - credit) in the deal currency: the entry's own transaction amount when it was
    booked in that currency, else the company amount converted at the order rate. Pure."""
    if deal and row.get("transaction_currency") == deal and row.get("net_tx") is not None:
        return flt(row.get("net_tx"))
    return flt(row.get("net")) / rate if rate else None


def _gl(cases, deals=None):
    """Income / cost per company and cost per account, from the ledger, for these case numbers.
    The ledger stays in the company currency (AED for NIKEON - UAE books); every figure is also given
    in the currency the case was sold in (deals: {company: (currency, rate)})."""
    if not cases or not frappe.db.has_column("GL Entry", "trade_file"):
        return [], []
    deals = deals or {}
    tx = frappe.db.has_column("GL Entry", "transaction_currency")
    tx_cols = (", gle.transaction_currency, sum(gle.debit_in_transaction_currency - gle.credit_in_transaction_currency)"
               " as net_tx") if tx else ""
    rows = frappe.db.sql(f"""
        select gle.company, acc.root_type, gle.account,
               sum(gle.debit - gle.credit) as net{tx_cols}
        from `tabGL Entry` gle join `tabAccount` acc on acc.name = gle.account
        where gle.is_cancelled = 0 and gle.trade_file in %(cases)s and acc.root_type in ('Income', 'Expense')
        group by gle.company, acc.root_type, gle.account{", gle.transaction_currency" if tx else ""}""",
        {"cases": tuple(cases)}, as_dict=True)
    by_company, lines = {}, {}
    for r in rows:
        deal, rate = deals.get(r.company, (None, 0))
        c = by_company.setdefault(r.company, {"company": r.company, "income": 0.0, "cost": 0.0,
                                              "currency": frappe.get_cached_value("Company", r.company, "default_currency"),
                                              "deal_currency": deal, "deal_rate": rate,
                                              "deal_income": 0.0, "deal_cost": 0.0, "deal_ok": bool(deal)})
        d = to_deal(r, deal, rate)
        if d is None:
            c["deal_ok"] = False
            d = 0
        if r.root_type == "Income":
            c["income"] += -flt(r.net)
            c["deal_income"] += -d
        else:
            c["cost"] += flt(r.net)
            c["deal_cost"] += d
            ln = lines.setdefault((r.company, r.account), {"company": r.company, "account": r.account, "amount": 0.0,
                                                           "currency": c["currency"], "deal_amount": 0.0,
                                                           "deal_currency": deal})
            ln["amount"] += flt(r.net)
            ln["deal_amount"] += d
    for c in by_company.values():
        for pre in ("", "deal_"):
            inc, cost = c[pre + "income"], c[pre + "cost"]
            c[pre + "profit"] = flt(inc - cost, 2)
            # no sale booked yet: a margin would read -100%; show none
            c[pre + "margin_percent"] = flt((inc - cost) / cost * 100, 2) if cost and inc else None
            c[pre + "income"], c[pre + "cost"] = flt(inc, 2), flt(cost, 2)
    out_lines = [dict(v, amount=flt(v["amount"], 2), deal_amount=flt(v["deal_amount"], 2)) for v in lines.values()]
    return list(by_company.values()), sorted(out_lines, key=lambda x: -x["amount"])


@frappe.whitelist()
def case_accounts(opportunity):
    doc = safe_scope("Opportunity", opportunity)
    from ipsol_comms.services.common import can_see_pricing
    if not can_see_pricing():
        frappe.throw("Case accounts and profit are visible to management only.", frappe.PermissionError)
    from ipsol_comms.services.case_orders import build as orders_build
    orders = orders_build(doc)
    cases = orders["cases"]
    opp_cur = doc.get("currency")
    companies_ = {frappe.db.get_value("Trade File", c, "company") for c in cases} | {doc.get("company")}
    deals = {c: deal_currency(c, orders["sales_orders"], opp_cur) for c in companies_ if c}
    for c, (cur, rate) in list(deals.items()):
        if cur and not rate:  # no order yet: today's rate
            from erpnext.setup.utils import get_exchange_rate
            company_cur = frappe.get_cached_value("Company", c, "default_currency")
            deals[c] = (cur, 1.0 if cur == company_cur else flt(get_exchange_rate(cur, company_cur)))
    booked, cost_lines = _gl(cases, deals)
    expenses = frappe.get_list("Expense Entry", filters={"trade_file": ["in", cases], "docstatus": ["<", 2]},
                               fields=["name", "company", "posting_date", "expense_type", "amount", "account_currency",
                                       "base_amount", "payee", "reference_no", "description", "docstatus",
                                       "journal_entry", "trade_file"],
                               order_by="posting_date desc", limit_page_length=200) if cases else []
    # planned: latest costing (NIKEON) and landed cost (IPSOL)
    planned = []
    for o in orders["opportunities"]:
        cs = frappe.get_all("Costing Sheet", filters={"opportunity": o}, fields=["name", "currency", "total_cost",
                            "selling_total", "offer_total", "margin_amount", "margin_percent", "quotation"],
                            order_by="creation desc", limit=1)
        if cs:
            row = dict(cs[0])
            # the customer pays the offer total (selling + freight charged separately)
            row["selling_total"] = flt(row.pop("offer_total", 0)) or flt(row.get("selling_total"))
            planned.append({"type": "Costing Sheet", **row})
        meta = frappe.get_meta("Landed Cost Sheet")
        fields = [f for f in ("name", "currency", "landed_cost", "selling_total", "margin_amount", "margin_percent",
                              "quotation") if f == "name" or meta.has_field(f)]
        lcs = frappe.get_all("Landed Cost Sheet", filters={"opportunity": o}, fields=fields,
                             order_by="creation desc", limit=1)
        if lcs:
            # landed cost totals are in PKR; the sheet's currency field is the supplier offer's
            planned.append({"type": "Landed Cost Sheet", **lcs[0], "currency": "PKR"})
    # committed: orders not yet fully invoiced
    so_value = {}
    for s in orders["sales_orders"]:
        if s.docstatus == 1:
            so_value[s.currency] = so_value.get(s.currency, 0) + flt(s.grand_total)
    po_value = {}
    for p in orders["purchase_orders"]:
        if p.docstatus == 1:
            po_value[p.currency] = po_value.get(p.currency, 0) + flt(p.grand_total)
    untagged = _untagged(orders)
    # invoices still in draft do not book income yet
    drafts = []
    for dt in ("Sales Invoice", "Purchase Invoice"):
        if cases and frappe.get_meta(dt).has_field("trade_file"):
            for r in frappe.get_all(dt, filters={"trade_file": ["in", cases], "docstatus": 0},
                                    fields=["name", "grand_total", "currency"]):
                drafts.append({"doctype": dt, **r})
    companies = sorted({s.company for s in orders["sales_orders"]} | {p.company for p in orders["purchase_orders"]}
                       | {frappe.db.get_value("Opportunity", o, "company") for o in orders["opportunities"]})
    accounts = {}
    for c in companies:
        if not c:
            continue
        accounts[c] = frappe.get_all("Account", filters={"company": c, "is_group": 0, "disabled": 0,
                                     "account_type": ["in", ["Bank", "Cash"]]},
                                     fields=["name", "account_currency"], limit_page_length=100)
    return {"cases": cases, "case_by_company": {frappe.db.get_value("Trade File", c, "company"): c for c in cases},
            "booked": booked, "cost_lines": cost_lines[:40], "expenses": expenses, "planned": planned,
            "order_value": so_value, "purchase_value": po_value, "untagged": untagged, "draft_invoices": drafts,
            "cost_types": case_cost_types(), "pay_accounts": accounts, "today": nowdate()}


def _untagged(orders):
    """Submitted invoices of the case that do not carry the case number - their amounts are missing above."""
    if not frappe.get_meta("Sales Invoice").has_field("trade_file"):
        return []
    out = []
    for dt, rows in (("Sales Invoice", orders["sales_invoices"]), ("Purchase Invoice", orders["purchase_invoices"])):
        for r in rows:
            if r.docstatus == 1 and not frappe.db.get_value(dt, r.name, "trade_file"):
                out.append({"doctype": dt, "name": r.name, "grand_total": r.grand_total, "currency": r.currency})
    return out


@frappe.whitelist(methods=["POST"])
def add_cost(opportunity, company, expense_type, amount, paid_from, payee=None, reference_no=None,
             description=None, posting_date=None, submit=1):
    """One cost of the case as an Expense Entry: it posts to the company ledger tagged with the case number."""
    doc = safe_scope("Opportunity", opportunity)
    from ipsol_comms.services.case_orders import case_scope
    _opps, cases = case_scope(doc)
    case = next((c for c in cases if frappe.db.get_value("Trade File", c, "company") == company), None)
    if not case:
        frappe.throw(f"This inquiry has no case number for {company} yet.")
    if expense_type not in case_cost_types():
        frappe.throw("Choose a case cost type from the list.")
    if not frappe.has_permission("Expense Entry", "create"):
        frappe.throw("Not permitted", frappe.PermissionError)
    e = frappe.get_doc({"doctype": "Expense Entry", "company": company, "posting_date": posting_date or nowdate(),
                        "expense_type": expense_type, "trade_file": case, "paid_from": paid_from,
                        "amount": flt(amount), "payee": payee, "reference_no": reference_no,
                        "description": description})
    e.insert()
    if frappe.utils.cint(submit):
        e.submit()
    return {"expense_entry": e.name, "journal_entry": e.get("journal_entry"), "docstatus": e.docstatus}
