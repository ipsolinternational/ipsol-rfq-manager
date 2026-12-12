"""Estimate (landed cost sheet) against actual (books, by case number) for each import."""

import frappe
from frappe.utils import flt


def execute(filters=None):
    f = frappe._dict(filters or {})
    cond = {"case_no": ["is", "set"]}
    if f.get("from_date"):
        cond["creation"] = [">=", f.from_date]
    sheets = frappe.get_all("Landed Cost Sheet", filters=cond, order_by="creation desc", limit=1000, fields=[
        "name", "case_no", "customer_name", "quotation", "landed_cost", "selling_total", "margin_percent",
        "actual_cost", "actual_sales", "actual_margin_percent", "cost_variance", "actuals_on"])
    rows = []
    for s in sheets:
        rows.append(dict(s, est_margin=flt(s.selling_total) - flt(s.landed_cost),
                         act_margin=flt(s.actual_sales) - flt(s.actual_cost)))
    cur = lambda fn, label, w=120: {"fieldname": fn, "label": label, "fieldtype": "Currency", "options": "PKR",
                                    "width": w}
    columns = [{"fieldname": "name", "label": "Landed Cost Sheet", "fieldtype": "Link",
                "options": "Landed Cost Sheet", "width": 140},
               {"fieldname": "case_no", "label": "Case", "fieldtype": "Data", "width": 110},
               {"fieldname": "customer_name", "label": "Customer", "fieldtype": "Data", "width": 160},
               {"fieldname": "quotation", "label": "Quotation", "fieldtype": "Link", "options": "Quotation",
                "width": 140},
               cur("landed_cost", "Estimated cost"), cur("actual_cost", "Actual cost"),
               cur("cost_variance", "Cost over estimate"), cur("selling_total", "Quoted (excl. GST)"),
               cur("actual_sales", "Actual sales"), cur("est_margin", "Estimated margin"),
               cur("act_margin", "Actual margin"),
               {"fieldname": "margin_percent", "label": "Est. margin %", "fieldtype": "Percent", "width": 100},
               {"fieldname": "actual_margin_percent", "label": "Actual margin %", "fieldtype": "Percent",
                "width": 110},
               {"fieldname": "actuals_on", "label": "Actuals updated", "fieldtype": "Datetime", "width": 150}]
    return columns, rows
