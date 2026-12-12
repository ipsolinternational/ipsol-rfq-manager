from frappe import _

from ipsol_comms.services.accounting import case_profit_rows


def execute(filters=None):
    filters = filters or {}
    columns = [
        {"label": _("Case No."), "fieldname": "case_no", "fieldtype": "Link", "options": "Trade File", "width": 120},
        {"label": _("Company"), "fieldname": "company", "fieldtype": "Link", "options": "Company", "width": 200},
        {"label": _("Customer"), "fieldname": "customer", "fieldtype": "Data", "width": 220},
        {"label": _("Case Status"), "fieldname": "status", "fieldtype": "Data", "width": 140},
        {"label": _("Currency"), "fieldname": "currency", "fieldtype": "Link", "options": "Currency", "hidden": 1},
        {"label": _("Sales / Income"), "fieldname": "income", "fieldtype": "Currency", "options": "currency", "width": 130},
        {"label": _("Costs"), "fieldname": "cost", "fieldtype": "Currency", "options": "currency", "width": 130},
        {"label": _("Margin"), "fieldname": "margin", "fieldtype": "Currency", "options": "currency", "width": 130},
        {"label": _("Margin % on Cost"), "fieldname": "margin_percent", "fieldtype": "Percent", "width": 110},
    ]
    return columns, case_profit_rows(filters.get("company"), filters.get("from_date"), filters.get("to_date"),
                                     filters.get("case_no"))
