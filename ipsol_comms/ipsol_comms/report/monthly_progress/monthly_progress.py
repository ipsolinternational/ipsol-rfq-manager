"""What the company did each month: inquiries, quotations and orders, then sales,
costs, profit and the money that came in and went out (from the ledger, so imported
history counts too). Amounts are in the company currency."""

import frappe
from frappe.utils import getdate

from ipsol_comms.services import monthly_logic as logic


def _cur(label, fieldname, width=125):
    return {"fieldname": fieldname, "label": label, "fieldtype": "Currency", "options": "currency",
            "width": width}


def _int(label, fieldname, width=95):
    return {"fieldname": fieldname, "label": label, "fieldtype": "Int", "width": width}


def _by_month(sql, values):
    return {r[0]: r[1] for r in frappe.db.sql(sql, values)}


def execute(filters=None):
    f = frappe._dict(filters or {})
    company, start, end = f.company, getdate(f.from_date), getdate(f.to_date)
    currency = frappe.get_cached_value("Company", company, "default_currency")
    v = {"company": company, "start": start, "end": end}
    month = "date_format({}, '%%Y-%%m')"
    figures = {
        "inquiries": _by_month(f"""select {month.format('transaction_date')}, count(*) from `tabOpportunity`
            where company=%(company)s and transaction_date between %(start)s and %(end)s group by 1""", v),
        "quotations": _by_month(f"""select {month.format('transaction_date')}, count(*) from `tabQuotation`
            where company=%(company)s and docstatus=1 and transaction_date between %(start)s and %(end)s
            group by 1""", v),
        "quoted_value": _by_month(f"""select {month.format('transaction_date')}, sum(base_net_total)
            from `tabQuotation` where company=%(company)s and docstatus=1
            and transaction_date between %(start)s and %(end)s group by 1""", v),
        "orders": _by_month(f"""select {month.format('transaction_date')}, count(*) from `tabSales Order`
            where company=%(company)s and docstatus=1 and transaction_date between %(start)s and %(end)s
            group by 1""", v),
        "order_value": _by_month(f"""select {month.format('transaction_date')}, sum(base_net_total)
            from `tabSales Order` where company=%(company)s and docstatus=1
            and transaction_date between %(start)s and %(end)s group by 1""", v),
    }
    if frappe.db.table_exists("Outreach Account"):
        figures["intro_emails"] = _by_month(f"""select {month.format('intro_sent_on')}, count(*)
            from `tabOutreach Account` where (company=%(company)s or ifnull(company,'')='')
            and intro_sent_on between %(start)s and %(end)s group by 1""", v)

    gl = f"""select {month.format('gle.posting_date')}, sum({{amount}})
        from `tabGL Entry` gle join `tabAccount` acc on acc.name = gle.account
        where gle.company=%(company)s and gle.is_cancelled=0 and ifnull(gle.is_opening,'No')='No'
        and gle.posting_date between %(start)s and %(end)s and {{where}} group by 1"""
    direct = frappe.db.get_value("Account", {"company": company, "is_group": 1, "account_name": "Direct Expenses"},
                                 ["lft", "rgt"]) or (0, 0)
    v.update({"d_lft": direct[0], "d_rgt": direct[1]})
    in_direct = "(acc.lft between %(d_lft)s and %(d_rgt)s or acc.account_type='Cost of Goods Sold')"
    figures["sales"] = _by_month(gl.format(amount="gle.credit - gle.debit", where="acc.root_type='Income'"), v)
    figures["cost_of_sales"] = _by_month(gl.format(amount="gle.debit - gle.credit",
                                                   where=f"acc.root_type='Expense' and {in_direct}"), v)
    figures["overheads"] = _by_month(gl.format(amount="gle.debit - gle.credit",
                                               where=f"acc.root_type='Expense' and not {in_direct}"), v)
    cash = "acc.account_type in ('Bank','Cash') and gle.voucher_type != 'Period Closing Voucher'"
    figures["money_in"] = _by_month(gl.format(amount="gle.debit", where=cash), v)
    figures["money_out"] = _by_month(gl.format(amount="gle.credit", where=cash), v)

    rows = logic.assemble(logic.months(start, end), figures)
    for r in rows:
        r["currency"] = currency
    columns = [
        {"fieldname": "month", "label": "Month", "fieldtype": "Data", "width": 90},
        _int("Inquiries", "inquiries"), _int("Quotations", "quotations"),
        _cur("Quoted Value", "quoted_value"), _int("Orders Won", "orders"), _cur("Order Value", "order_value"),
        _cur("Sales", "sales"), _cur("Cost of Sales", "cost_of_sales"), _cur("Gross Profit", "gross_profit"),
        _cur("Overheads", "overheads"), _cur("Net Profit", "net_profit"),
        _cur("Profit to Date", "profit_to_date", 130),
        _cur("Money In", "money_in"), _cur("Money Out", "money_out"), _cur("Net Cash", "net_cash"),
        _int("Intro Emails", "intro_emails"),
        {"fieldname": "currency", "label": "Currency", "fieldtype": "Link", "options": "Currency", "hidden": 1},
    ]
    chart = {"data": {"labels": [r["month"] for r in rows], "datasets": [
        {"name": "Sales", "values": [r["sales"] for r in rows]},
        {"name": "Net Profit", "values": [r["net_profit"] for r in rows]},
        {"name": "Overheads", "values": [r["overheads"] for r in rows]}]},
        "type": "bar", "fieldtype": "Currency", "options": currency, "colors": ["#2f6fb2", "#2e9e5b", "#d9822b"]}
    last = rows[-1] if rows else {}
    summary = [
        {"label": "Sales (period)", "value": sum(r["sales"] for r in rows), "datatype": "Currency",
         "currency": currency},
        {"label": "Net Profit (period)", "value": last.get("profit_to_date", 0), "datatype": "Currency",
         "currency": currency, "indicator": "Green" if last.get("profit_to_date", 0) >= 0 else "Red"},
        {"label": "Inquiries", "value": sum(r["inquiries"] for r in rows), "datatype": "Int"},
        {"label": "Orders Won", "value": sum(r["orders"] for r in rows), "datatype": "Int"},
    ]
    return columns, rows, None, chart, summary
