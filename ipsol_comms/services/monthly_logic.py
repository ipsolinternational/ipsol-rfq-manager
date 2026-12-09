"""Month buckets for the Monthly Progress report (no frappe import, unit-tested)."""

import datetime as dt

MONEY = ("sales", "cost_of_sales", "gross_profit", "overheads", "net_profit", "profit_to_date",
         "money_in", "money_out", "net_cash")
COUNTS = ("inquiries", "quotations", "orders", "intro_emails")
VALUES = ("quoted_value", "order_value")


def months(start, end):
    """'YYYY-MM' keys from the month of start to the month of end."""
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def label(key):
    return dt.date(int(key[:4]), int(key[5:]), 1).strftime("%b %Y")


def assemble(keys, figures):
    """figures: {name: {month key: number}} -> one row per month with the derived columns."""
    rows, to_date = [], 0.0
    for key in keys:
        row = {"month": label(key)}
        for name in COUNTS + VALUES + ("sales", "cost_of_sales", "overheads", "money_in", "money_out"):
            row[name] = round(float((figures.get(name) or {}).get(key) or 0), 2)
        row["gross_profit"] = round(row["sales"] - row["cost_of_sales"], 2)
        row["net_profit"] = round(row["gross_profit"] - row["overheads"], 2)
        to_date += row["net_profit"]
        row["profit_to_date"] = round(to_date, 2)
        row["net_cash"] = round(row["money_in"] - row["money_out"], 2)
        rows.append(row)
    return rows
