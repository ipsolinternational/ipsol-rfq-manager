"""Phase 5: simple, correct accounting for IPSOL and NIKEON.

* Company defaults: sales and purchases land in the Trading cost center;
  overheads in Administration; indent commission in Indenting.
* NIKEON never holds stock (supplier ships to customer), so its goods are booked
  straight to purchases / cost of sales (perpetual inventory off while it has no
  entries). IPSOL keeps stock accounting for its Sadiqabad warehouse.
* Expense Entry: one screen for any expense -> a Journal Entry on submit.
* Indent Order: commission business; commission invoice to the principal.
"""

import frappe
from frappe.utils import flt, nowdate

COMMISSION_ITEM = "INDENTING-COMMISSION"

# label -> (account name, cost center kind); kind "case" = Trading + case number
# Expense type -> (ledger account name, cost center kind). A dict of account names keyed by company
# abbreviation picks the account per company. "admin" -> Administration, "case" -> Trading,
# "indent" -> Indenting cost center. Missing accounts are added under EXPENSE_PARENTS.
EXPENSE_TYPES = {
    # registration, legal, tax
    "Company Registration & Licences": ("Trade License & Renewal", "admin"),
    "Legal & Professional": ("Legal Expenses", "admin"),
    "Audit & Accounting Fees": ("Audit & Accounting Fees", "admin"),
    "Tax Filing & Compliance Fees": ("Legal & Compliance Filing", "admin"),
    "Income Tax / Corporate Tax": ({"IPSOL": "Pakistan Income Tax Expense", "NGT": "UAE Corporate Tax Expense"},
                                   "admin"),
    # office and people
    "Office Rent": ("Office Rent", "admin"),
    "Salaries": ("Salary", "admin"),
    "Staff Commission & Incentives": ("Commission on Sales", "admin"),
    "Staff Welfare & Medical": ("Staff Welfare & Medical", "admin"),
    "Staff Training & Certifications": ("Staff Training", "admin"),
    "Recruitment": ("Recruitment Expenses", "admin"),
    "Visas, Permits & Emirates ID": ("Employee Visas & Permits", "admin"),
    "Utilities (electricity, water, internet)": ("Utility Expenses", "admin"),
    "Telephone & Mobile": ("Telephone Expenses", "admin"),
    "Office Maintenance": ("Office Maintenance Expenses", "admin"),
    "Office Supplies & Consumables": ("Office Supplies & Consumables", "admin"),
    "Printing & Stationery": ("Print and Stationery", "admin"),
    "Postage & Courier (office)": ("Postal Expenses", "admin"),
    "Vehicle & Fuel": ("Vehicle & Fuel Expenses", "admin"),
    "Insurance (office / health)": ("Insurance Expense", "admin"),
    # software and IT
    "ERP Software (Frappe Cloud)": ("ERP / Software Subscriptions", "admin"),
    "AI Subscriptions (Claude, ChatGPT etc.)": ("AI Tools Subscriptions", "admin"),
    "Sales Tools (Apollo, LinkedIn etc.)": ("Sales & Prospecting Tools", "admin"),
    "Software Development Charges": ("Software Development Charges", "admin"),
    "Website, Domain & Email Hosting": ("Website, Domain & Email Hosting", "admin"),
    "IT Services & Computer Repairs": ("IT & Communication", "admin"),
    # sales and marketing
    "Marketing": ("Marketing Expenses", "admin"),
    "Business Development & Client Visits": ("Business Development Travel", "admin"),
    "Client Hospitality & Gifts": ("Marketing & Client Development", "admin"),
    "Trade Fairs & Exhibitions": ("Exhibitions & Trade Fairs", "admin"),
    "Samples to Customers": ("Samples Expense", "admin"),
    "Memberships & B2B Portals": ("Memberships & Subscriptions", "admin"),
    "Travel": ("Travel Expenses", "admin"),
    "Entertainment / Meals": ("Entertainment Expenses", "admin"),
    # bank, finance, FX
    "Bank Charges - Domestic": ("Bank Transfer Charges - Domestic", "admin"),
    "Bank Charges - International": ("Bank Transfer Charges - International", "admin"),
    "Bank Account Maintenance": ("Bank Account Maintenance Charges", "admin"),
    "Bank Compliance / KYC Fees": ("Bank Compliance / KYC Fees", "admin"),
    "Payment Gateway / Card Charges": ("Payment Gateway / Collection Charges", "admin"),
    "Currency Conversion Spread": ("Bank Currency Conversion Spread / Cost", "admin"),
    "Interest / Finance Charges": ("Interest Expense", "admin"),
    "Foreign Exchange Loss / Gain": ("Exchange Gain/Loss", "case"),
    "LC / Trade Finance Charges": ("Letter of Credit / Trade Finance Charges", "case"),
    "SWIFT / Correspondent Charges": ("SWIFT / Correspondent Bank Charges", "case"),
    # other
    "Penalties & Fines": ("Penalties & Fines", "admin"),
    "Donations & Charity": ("Donations & Charity", "admin"),
    "Bad Debts / Write-off": ("Write Off", "admin"),
    "Miscellaneous": ("Miscellaneous Expenses", "admin"),
    # cost of a case
    "Export Freight (case)": ("Export Freight - Cost of Sales", "case"),
    "Import Freight (case)": ("Import Freight - Cost of Sales", "case"),
    "Customs Clearance & Broker (case)": ("Customs Clearance & Broker Costs", "case"),
    "Customs Duty (case)": ("Customs Duty - Nonrecoverable", "case"),
    "Inspection / Testing / MTC (case)": ("Inspection / Testing / MTC Costs", "case"),
    "Cargo Insurance (case)": ("Cargo Insurance", "case"),
    "Certificates / Documentation (case)": ("Certificate of Origin / Documentation", "case"),
    "Inland Transport (case)": ("Inland Transportation", "case"),
    "Port & Terminal Handling (case)": ("Port & Terminal Handling", "case"),
    "Demurrage & Detention (case)": ("Demurrage & Detention - Direct", "case"),
    "Export Packing & Crating (case)": ("Export Packing & Crating", "case"),
    "Destination Delivery (case)": ("Destination Delivery Cost", "case"),
    "Other Direct Costs (case)": ("Other Direct Job Costs", "case"),
    "Third-Party Commission (case)": ("Third-Party Commission - Trading", "case"),
    "Indent Courier & Documentation (case)": ("Indenting Courier & Documentation", "indent"),
    "Indent Inspection (case)": ("Indenting Client-Specific Inspection", "indent"),
    "Indent Supplier Coordination (case)": ("Indenting Supplier Coordination Costs", "indent"),
    "Indent Tender & Bid Charges (case)": ("Indenting Tender & Bid Charges", "indent"),
    "Indent Third-Party Commission (case)": ("Third-Party Commission - Indenting", "indent"),
}

# Where a missing expense account is added: first group found wins.
EXPENSE_PARENTS = {
    "admin": ("Operating Overheads - Detailed", "Indirect Expenses"),
    "case": ("Trading Direct Costs", "Direct Expenses"),
    "indent": ("Indenting Direct Costs", "Direct Expenses"),
}


def expense_account_name(abbr, expense_type):
    name = EXPENSE_TYPES[expense_type][0]
    return name.get(abbr) or next(iter(name.values())) if isinstance(name, dict) else name

# Item group -> account name used on bills / invoices (expense) or income.
GROUP_EXPENSE = {
    "Freight & Shipping Charges": {"IPSOL": "Import Freight - Cost of Sales", "NGT": "Export Freight - Cost of Sales"},
    "Customs Clearance Services": "Customs Clearance & Broker Costs",
    "Cargo Insurance & Other Charges": "Cargo Insurance",
    "Inspection, Testing & Certification": "Inspection / Testing / MTC Costs",
    "Packing, Handling & Storage": "Export Packing & Crating",
    "Local Transport & Haulage": "Inland Transportation",
}


def _account(company, account_name):
    return frappe.db.get_value("Account", {"account_name": account_name, "company": company, "is_group": 0},
                               "name")


def expense_account(company, expense_type, create=True):
    """Ledger account of an expense type in a company; adds it under the right group when missing."""
    abbr = frappe.get_cached_value("Company", company, "abbr")
    name = expense_account_name(abbr, expense_type)
    acc = _account(company, name)
    if acc or not create:
        return acc
    for group in EXPENSE_PARENTS[EXPENSE_TYPES[expense_type][1]]:
        parent = frappe.db.get_value("Account", {"account_name": group, "company": company, "is_group": 1}, "name")
        if parent:
            doc = frappe.get_doc({"doctype": "Account", "account_name": name, "company": company,
                                  "parent_account": parent, "is_group": 0, "root_type": "Expense",
                                  "report_type": "Profit and Loss"})
            doc.flags.ignore_permissions = True
            doc.insert()
            return doc.name
    return None


def ensure_expense_accounts():
    for company in frappe.get_all("Company", pluck="name"):
        for expense_type in EXPENSE_TYPES:
            try:
                expense_account(company, expense_type)
            except Exception:
                frappe.log_error(title=f"IPSOL Comms could not add the account for {expense_type} ({company})")


def _cost_center(company, kind):
    abbr = frappe.get_cached_value("Company", company, "abbr")
    name = {"admin": "Administration", "case": "Trading", "indent": "Indenting"}.get(kind, "Trading")
    cc = f"{name} - {abbr}"
    return cc if frappe.db.exists("Cost Center", cc) else frappe.get_cached_value("Company", company, "cost_center")


# ------------------------------------------------------------------- setup
def ensure_company_defaults():
    for company in frappe.get_all("Company", fields=["name", "abbr", "cost_center", "enable_perpetual_inventory",
                                                     "tax_id"]):
        updates = {}
        trading = f"Trading - {company.abbr}"
        if company.cost_center == f"Administration - {company.abbr}" and frappe.db.exists("Cost Center", trading):
            updates["cost_center"] = trading
        if company.abbr == "NGT":
            no_entries = not frappe.db.exists("GL Entry", {"company": company.name}) and \
                not frappe.db.exists("Stock Ledger Entry", {"company": company.name})
            if company.enable_perpetual_inventory and no_entries:
                updates["enable_perpetual_inventory"] = 0
            direct = _account(company.name, "Trading Purchases / COGS - Direct Delivery")
            if direct and no_entries:
                updates["default_expense_account"] = direct
            if not company.tax_id:
                updates["tax_id"] = "105220111600001"
        if updates:
            frappe.db.set_value("Company", company.name, updates)
    frappe.clear_cache(doctype="Company")


def ensure_item_group_defaults():
    for group, accounts in GROUP_EXPENSE.items():
        if not frappe.db.exists("Item Group", group):
            continue
        doc = frappe.get_doc("Item Group", group)
        changed = False
        for company in frappe.get_all("Company", fields=["name", "abbr"]):
            if any(r.company == company.name for r in doc.get("item_group_defaults") or []):
                continue
            name = accounts.get(company.abbr) if isinstance(accounts, dict) else accounts
            account = _account(company.name, name) if name else None
            if account:
                doc.append("item_group_defaults", {"company": company.name, "expense_account": account,
                                                   "buying_cost_center": _cost_center(company.name, "case")})
                changed = True
        if changed:
            doc.save(ignore_permissions=True)
    group = "Indenting & Commission Services"
    if frappe.db.exists("Item Group", group):
        doc = frappe.get_doc("Item Group", group)
        changed = False
        for company in frappe.get_all("Company", fields=["name"]):
            if any(r.company == company.name for r in doc.get("item_group_defaults") or []):
                continue
            income = _account(company.name, "Indenting Commission Income")
            if income:
                doc.append("item_group_defaults", {"company": company.name, "income_account": income,
                                                   "selling_cost_center": _cost_center(company.name, "indent")})
                changed = True
        if changed:
            doc.save(ignore_permissions=True)


def ensure_commission_item():
    if frappe.db.exists("Item", COMMISSION_ITEM):
        return
    group = "Indenting & Commission Services"
    frappe.get_doc({"doctype": "Item", "item_code": COMMISSION_ITEM, "item_name": "Indenting Commission",
                    "item_group": group if frappe.db.exists("Item Group", group) else "Services",
                    "stock_uom": "Nos", "is_stock_item": 0, "is_sales_item": 1, "is_purchase_item": 0,
                    "description": "Commission on indent order"}).insert(ignore_permissions=True)


def ensure_accounting():
    for step in (ensure_company_defaults, ensure_item_group_defaults, ensure_commission_item,
                 ensure_expense_accounts):
        try:
            step()
        except Exception:
            frappe.log_error(title=f"IPSOL Comms accounting setup step {step.__name__} failed")


# ----------------------------------------------------------- Expense Entry
@frappe.whitelist()
def expense_types():
    return list(EXPENSE_TYPES)


def expense_validate(doc):
    if doc.expense_type not in EXPENSE_TYPES:
        frappe.throw("Choose an expense type from the list.")
    kind = EXPENSE_TYPES[doc.expense_type][1]
    doc.expense_account = expense_account(doc.company, doc.expense_type)
    account_name = expense_account_name(frappe.get_cached_value("Company", doc.company, "abbr"), doc.expense_type)
    if not doc.expense_account:
        frappe.throw(f"Account '{account_name}' is missing in {doc.company}.")
    if kind in ("case", "indent") and not doc.trade_file and kind == "case":
        frappe.msgprint("Tip: select the Case No. so this cost shows in the case's profit.", indicator="blue",
                        alert=True)
    doc.cost_center = doc.cost_center or _cost_center(doc.company, kind)
    company_currency = frappe.get_cached_value("Company", doc.company, "default_currency")
    doc.account_currency = frappe.db.get_value("Account", doc.paid_from, "account_currency") or company_currency
    if doc.account_currency == company_currency:
        doc.exchange_rate = 1
    elif not flt(doc.exchange_rate) or flt(doc.exchange_rate) == 1:
        from erpnext.setup.utils import get_exchange_rate
        doc.exchange_rate = flt(get_exchange_rate(doc.account_currency, company_currency, doc.posting_date)) or 1
    doc.base_amount = flt(flt(doc.amount) * flt(doc.exchange_rate), 2)
    if flt(doc.amount) <= 0:
        frappe.throw("Enter the amount paid.")


def expense_submit(doc):
    company_currency = frappe.get_cached_value("Company", doc.company, "default_currency")
    multi = doc.account_currency != company_currency
    je = frappe.get_doc({
        "doctype": "Journal Entry", "voucher_type": "Journal Entry", "company": doc.company,
        "posting_date": doc.posting_date, "multi_currency": 1 if multi else 0,
        "cheque_no": doc.reference_no or doc.name, "cheque_date": doc.posting_date,
        "user_remark": f"{doc.expense_type}: {doc.description or ''} (Expense Entry {doc.name})"[:500],
        "accounts": [
            {"account": doc.expense_account, "debit_in_account_currency": doc.base_amount,
             "cost_center": doc.cost_center},
            {"account": doc.paid_from, "credit_in_account_currency": flt(doc.amount),
             "exchange_rate": flt(doc.exchange_rate) if multi else 1, "cost_center": doc.cost_center},
        ],
    })
    if doc.trade_file and frappe.get_meta("Journal Entry Account").has_field("trade_file"):
        for row in je.accounts:
            row.trade_file = doc.trade_file
    je.insert(ignore_permissions=True)
    je.submit()
    doc.db_set("journal_entry", je.name)


def expense_cancel(doc):
    if doc.journal_entry and frappe.db.get_value("Journal Entry", doc.journal_entry, "docstatus") == 1:
        frappe.get_doc("Journal Entry", doc.journal_entry).cancel()


# ------------------------------------------------------------ Indent Order
def indent_name(doc):
    from ipsol_comms.services.costing import case_revision_name
    name, _ = case_revision_name("IND", "Indent Order", doc.opportunity) if doc.opportunity else (None, None)
    if not name:
        from frappe.model.naming import make_autoname
        name = make_autoname("IND-.YYYY.-.#####", doc=doc)
    doc.name = name


def indent_validate(doc):
    if doc.opportunity:
        doc.trade_file = frappe.db.get_value("Opportunity", doc.opportunity, "custom_case_no")
        doc.company = doc.company or frappe.db.get_value("Opportunity", doc.opportunity, "company")
    if doc.commission_basis == "Percentage":
        doc.commission_amount = flt(flt(doc.order_value) * flt(doc.commission_percent) / 100, 2)
    if doc.sales_invoice and doc.status not in ("Commission Received", "Cancelled"):
        outstanding = frappe.db.get_value("Sales Invoice", doc.sales_invoice, ["docstatus", "outstanding_amount"],
                                          as_dict=True) or {}
        if outstanding.get("docstatus") == 1:
            doc.status = "Commission Received" if flt(outstanding.get("outstanding_amount")) <= 0 \
                else "Commission Invoiced"


def indent_update(doc):
    from ipsol_comms.services.cases import recompute
    if doc.opportunity:
        try:
            recompute(doc.opportunity, source=("Indent Order", doc.name))
        except Exception:
            frappe.log_error(title="IPSOL case status after indent update failed")


def _principal_customer(supplier, company, currency):
    """The principal is invoiced for the commission, so it needs a Customer record."""
    name = frappe.db.get_value("Customer", {"customer_name": supplier}, "name")
    if name:
        return name
    group = frappe.db.get_single_value("Selling Settings", "customer_group") or \
        frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
    territory = frappe.db.get_single_value("Selling Settings", "territory") or \
        frappe.db.get_value("Territory", {"is_group": 0}, "name")
    receivable = frappe.db.get_value("Account", {"account_name": "Commission Receivable - USD", "company": company},
                                     "name") if currency == "USD" else None
    doc = frappe.get_doc({"doctype": "Customer", "customer_name": supplier, "customer_type": "Company",
                          "customer_group": group, "territory": territory, "default_currency": currency,
                          "accounts": [{"company": company, "account": receivable}] if receivable else []})
    doc.insert(ignore_permissions=True)
    return doc.name


@frappe.whitelist()
def make_commission_invoice(indent_order):
    ind = frappe.get_doc("Indent Order", indent_order)
    if not frappe.has_permission("Sales Invoice", "create"):
        frappe.throw("Not permitted", frappe.PermissionError)
    if ind.sales_invoice and frappe.db.exists("Sales Invoice", {"name": ind.sales_invoice, "docstatus": ["<", 2]}):
        return ind.sales_invoice
    if ind.status != "Customer Paid Principal":
        frappe.throw("The commission is invoiced once the principal confirms the customer has paid.")
    if flt(ind.commission_amount) <= 0:
        frappe.throw("Enter the commission percentage or amount.")
    from erpnext.setup.utils import get_exchange_rate

    customer = _principal_customer(ind.principal, ind.company, ind.currency)
    company_currency = frappe.get_cached_value("Company", ind.company, "default_currency")
    si = frappe.get_doc({
        "doctype": "Sales Invoice", "company": ind.company, "customer": customer, "currency": ind.currency,
        "conversion_rate": 1 if ind.currency == company_currency else
        flt(get_exchange_rate(ind.currency, company_currency, nowdate())) or 1,
        "posting_date": nowdate(), "cost_center": _cost_center(ind.company, "indent"),
        "custom_indent_order": ind.name, "remarks": f"Commission on indent {ind.name} "
        f"(principal order {ind.principal_order_ref or '-'}, customer PO {ind.customer_po_no or '-'})",
        "items": [{"item_code": COMMISSION_ITEM, "qty": 1, "rate": flt(ind.commission_amount),
                   "description": f"Commission {flt(ind.commission_percent):g}% on {ind.currency} "
                                  f"{flt(ind.order_value):,.2f} - {ind.customer_name or ind.customer} "
                                  f"PO {ind.customer_po_no or ''}",
                   "cost_center": _cost_center(ind.company, "indent")}],
    })
    if si.meta.has_field("trade_file") and ind.trade_file:
        si.trade_file = ind.trade_file
    si.insert()
    ind.db_set({"sales_invoice": si.name})
    return si.name


def commission_invoice_submitted(doc, method=None):
    if doc.get("custom_indent_order") and frappe.db.exists("Indent Order", doc.custom_indent_order):
        frappe.db.set_value("Indent Order", doc.custom_indent_order,
                            {"sales_invoice": doc.name, "status": "Commission Invoiced"})


def daily_indent_refresh():
    for name in frappe.get_all("Indent Order", filters={"status": "Commission Invoiced"}, pluck="name"):
        try:
            doc = frappe.get_doc("Indent Order", name)
            doc.save(ignore_permissions=True)    # validate() moves it to Commission Received when paid
        except Exception:
            frappe.log_error(title=f"IPSOL indent refresh {name} failed")
    frappe.db.commit()


# --------------------------------------------------------- Case Profitability
def case_profit_rows(company=None, from_date=None, to_date=None, trade_file=None):
    if not frappe.db.has_column("GL Entry", "trade_file"):
        return []
    conditions, values = ["gle.is_cancelled = 0", "ifnull(gle.trade_file, '') != ''"], {}
    if company:
        conditions.append("gle.company = %(company)s"); values["company"] = company
    if from_date:
        conditions.append("gle.posting_date >= %(from_date)s"); values["from_date"] = from_date
    if to_date:
        conditions.append("gle.posting_date <= %(to_date)s"); values["to_date"] = to_date
    if trade_file:
        conditions.append("gle.trade_file = %(trade_file)s"); values["trade_file"] = trade_file
    rows = frappe.db.sql(f"""
        select gle.trade_file as case_no, gle.company,
               sum(case when acc.root_type = 'Income' then gle.credit - gle.debit else 0 end) as income,
               sum(case when acc.root_type = 'Expense' then gle.debit - gle.credit else 0 end) as cost
        from `tabGL Entry` gle join `tabAccount` acc on acc.name = gle.account
        where {' and '.join(conditions)}
        group by gle.trade_file, gle.company
        order by gle.trade_file desc
    """, values, as_dict=True)
    for row in rows:
        tf = frappe.db.get_value("Trade File", row.case_no, ["customer_name", "case_status", "opportunity"],
                                 as_dict=True) or {}
        row.customer = tf.get("customer_name")
        row.status = tf.get("case_status")
        row.opportunity = tf.get("opportunity")
        row.margin = flt(row.income) - flt(row.cost)
        row.margin_percent = flt(row.margin / row.cost * 100, 2) if flt(row.cost) else 0
        row.currency = frappe.get_cached_value("Company", row.company, "default_currency")
    return rows


# ------------------------------------------------ party account per currency
# NIKEON bills customers in USD/EUR/GBP but the company default receivable is
# the AED one, so ERPNext refuses the invoice ("Party Account ... currency (AED)
# and document currency (USD) should be same"). When a customer or supplier is
# first used in a foreign currency, link it to that company's account in the
# same currency (e.g. "Trade Receivables - USD - NGT"); every later invoice and
# payment then picks it up by itself.
PARTY_ACCOUNT_TYPE = {"Customer": ("Receivable", "default_receivable_account"),
                      "Supplier": ("Payable", "default_payable_account")}


def party_account(party_type, party, company, currency):
    """The party's account in `company` for `currency`; adds the link if needed.
    Returns None when nothing needs to (or can) change."""
    if not (party and company and currency) or party_type not in PARTY_ACCOUNT_TYPE:
        return None
    account_type, default_field = PARTY_ACCOUNT_TYPE[party_type]
    linked = frappe.db.get_value("Party Account", {"parenttype": party_type, "parent": party, "company": company},
                                 "account")
    if linked:
        return linked
    default = frappe.get_cached_value("Company", company, default_field)
    if default and frappe.get_cached_value("Account", default, "account_currency") == currency:
        return default
    # one party = one currency per company in ERPNext: don't fight existing books
    used = frappe.db.get_value("GL Entry", {"party_type": party_type, "party": party, "company": company,
                                            "is_cancelled": 0}, "account_currency")
    if used and used != currency:
        return None
    candidates = frappe.get_all("Account", filters={"company": company, "account_type": account_type,
                                                    "account_currency": currency, "is_group": 0, "disabled": 0},
                                pluck="name", order_by="name")
    # prefer the trade account over commission / inter-company ones
    plain = [a for a in candidates if not any(w in a.lower() for w in ("commission", "inter-company", "intercompany"))]
    account = (plain or candidates or [None])[0]
    if not account:
        return None
    row = frappe.new_doc("Party Account", parent_doc=frappe.get_doc(party_type, party), parentfield="accounts")
    row.update({"company": company, "account": account})
    row.idx = (frappe.db.count("Party Account", {"parenttype": party_type, "parent": party}) or 0) + 1
    row.db_insert()
    frappe.clear_document_cache(party_type, party)
    return account


def set_party_account(doc, method=None):
    """before_validate on orders and invoices (draft only)."""
    if doc.docstatus != 0:
        return
    if doc.doctype in ("Sales Order", "Sales Invoice"):
        account = party_account("Customer", doc.get("customer"), doc.company, doc.currency)
        field = "debit_to"
    else:
        account = party_account("Supplier", doc.get("supplier"), doc.company, doc.currency)
        field = "credit_to"
    if not account or not doc.meta.has_field(field) or doc.get(field) == account or \
            frappe.get_cached_value("Account", account, "account_currency") != doc.currency:
        return
    current = doc.get(field)
    if not current or frappe.get_cached_value("Account", current, "account_currency") != doc.currency:
        doc.set(field, account)
