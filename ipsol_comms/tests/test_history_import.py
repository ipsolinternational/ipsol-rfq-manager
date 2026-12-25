import datetime as dt

from ipsol_comms.services import history_logic as logic

IP, NG = "IPSOL INTERNATIONAL (PRIVATE) LIMITED", "NIKEON GENERAL TRADING - FZCO"
COMPANIES = {IP: "PKR", NG: "AED"}
D = dt.date(2026, 3, 1)


def wb(cases=(), money=(), case_exp=(), comp_exp=(), partners=None):
    partners = partners if partners is not None else [
        [IP, "Ahmad", "Partner 1", 0.5, "PKR", 100000, 100000, D, None],
        [IP, "Bilal", "Partner 2", 0.5, "PKR", 100000, 0, None, None],
        [NG, "Ahmad", "Partner 1", 0.5, "AED", None, None, None, None],
        [NG, "Bilal", "Partner 2", 0.5, "AED", None, None, None, None]]
    return {
        "Partners": [["Company", "Partner", "Partner Code", "Share %", "Currency", "Share Capital Subscribed",
                      "Share Capital Paid In", "Date Paid In", "Notes"]] + list(partners),
        "Cases": [["Case No", "Company", "Customer", "Case Type", "Customer PO No", "PO Date", "Invoice No",
                   "Invoice Date", "Currency", "Exchange Rate", "Sale Amount (excl. tax)", "Sales Tax / VAT",
                   "Total Invoiced", "Supplier", "Supplier Cost", "Status", "Notes"]] + list(cases),
        "Money In-Out": [["Case No", "Date", "Type", "Party", "Currency", "Amount", "Bank Charges", "Through",
                          "Reference", "Notes"]] + list(money),
        "Case Expenses": [["Case No", "Date", "Expense Type", "Description", "Paid To", "Currency", "Amount",
                           "Paid By", "Reference"]] + list(case_exp),
        "Company Expenses": [["Date", "Company", "Expense Type", "Description", "Paid To", "Currency", "Amount",
                              "Paid By", "Reference"]] + list(comp_exp),
    }


def balanced(entry):
    return round(sum(l["debit"] for l in entry["lines"]) - sum(l["credit"] for l in entry["lines"]), 2) == 0


def test_full_case_in_foreign_currency_balances():
    book = wb(cases=[["C-1", NG, "Engro", "Trading", "PO1", D, "INV1", D, "USD", 3.6725, 1000, 0, None,
                      "Supplier X", 700, "Closed - Paid", None]],
              money=[["C-1", D, "Customer Receipt", "Engro", "USD", 1000, 15, "Company Bank", None, None],
                     ["C-1", D, "Supplier Payment", "Supplier X", "USD", 700, None, "Partner 1", None, None]],
              case_exp=[["C-1", D, "Export Freight (case)", "Sea", "Forwarder", "AED", 400, "Partner 2", None],
                        ["C-1", D, "Foreign Exchange Loss / Gain", "rate", None, "USD", -10, "Company Bank", None]])
    plan, partners, cases = logic.build(book, COMPANIES, {}, lambda a, b, d: 3.6725, D)
    assert plan.errors == []
    assert all(balanced(e) for e in plan.entries)
    titles = [e["title"] for e in plan.entries]
    assert any("sale" in t for t in titles) and any("supplier cost" in t for t in titles)
    sale = next(e for e in plan.entries if "sale" in e["title"])
    assert sale["lines"][1]["credit"] == 3672.5 and sale["case"] == "C-1"
    receipt = next(e for e in plan.entries if "customer receipt" in e["title"])
    assert receipt["lines"][0]["key"] == ("source", "Company Bank", "USD") and receipt["lines"][0]["amount"] == 985
    gain = next(e for e in plan.entries if "Foreign Exchange" in e["title"])
    assert gain["lines"][1]["key"] == ("expense", "Foreign Exchange Loss / Gain") and gain["lines"][1]["credit"] > 0
    assert ("NIKEON GENERAL TRADING - FZCO", "Partner 2") in partners


def test_capital_and_company_expense_and_keys_stable():
    book = wb(comp_exp=[[D, IP, "Company Registration & Licences", "SECP", "SECP", "PKR", 25000, "Partner 1", None]])
    plan, _, _ = logic.build(book, COMPANIES, {}, lambda a, b, d: 1, D)
    assert plan.errors == []
    capital = next(e for e in plan.entries if "Share capital" in e["title"])
    assert capital["lines"][1]["key"] == ("capital",)
    again, _, _ = logic.build(book, COMPANIES, {}, lambda a, b, d: 1, D)
    assert [e["key"] for e in plan.entries] == [e["key"] for e in again.entries]


def test_errors_are_reported_per_row():
    book = wb(cases=[["C-2", "", "X", None, None, None, None, None, "PKR", 1, 10, 0, None, None, 0, None, None]],
              money=[["C-9", D, "Customer Receipt", None, "PKR", 5, None, "Company Bank", None, None]],
              partners=[[IP, "", "Partner 1", 0.5, "PKR", None, None, None, None]],
              comp_exp=[[D, IP, "Office Rent", None, None, "PKR", 100, "Partner 1", None]])
    plan, _, _ = logic.build(book, COMPANIES, {"C-9": IP}, lambda a, b, d: 1, D)
    text = " | ".join(plan.errors)
    assert "Cases row 2" in text and "Partners row 2" in text and "Company Expenses row 2" in text
    assert not any("Money In-Out" in e for e in plan.errors)   # C-9 is known in ERPNext


def test_partner_money_dividend_and_paid_in():
    book = wb()
    book["Partner Money"] = [["Date", "Company", "Partner Code", "Type", "Currency", "Amount", "Through", "Reference",
                              "Notes"],
                             [D, IP, "Partner 2", "Dividend Paid", "PKR", 50000, "Company Bank", None, None],
                             [D, IP, "Partner 1", "Partner Money Paid In", "PKR", 20000, "Company Bank", None, None],
                             [D, IP, "Partner 1", "Repayment / Drawing to Partner", "PKR", 5000, "Cash", None, None]]
    plan, _, _ = logic.build(book, COMPANIES, {}, lambda a, b, d: 1, D)
    assert plan.errors == []
    pm = [e for e in plan.entries if e["sheet"] == "Partner Money"]
    assert len(pm) == 3 and all(balanced(e) for e in pm)
    assert pm[0]["lines"][0]["key"] == ("dividends",) and pm[0]["lines"][0]["debit"] == 50000
    assert pm[1]["lines"][1]["key"] == ("source", "Partner 1", "PKR") and pm[1]["lines"][1]["credit"] == 20000
    assert pm[2]["lines"][0]["key"] == ("source", "Partner 1", "PKR") and pm[2]["lines"][1]["key"][1] == "Cash"


def test_cost_centers_follow_case_type_and_expense_type():
    kinds = {"AI Subscriptions (Claude, ChatGPT etc.)": "admin", "Export Freight (case)": "case",
             "Indent Courier & Documentation (case)": "indent"}
    book = wb(cases=[["C-2", IP, "OGDCL", "Indent (Commission)", "PO2", D, "INV2", D, "USD", 280, 500, 0, None,
                      None, None, "Open", None],
                     ["C-3", IP, "PSO", "Trading", "PO3", D, "INV3", D, "PKR", None, 100000, 0, None,
                      "Sup", 80000, "Open", None]],
              case_exp=[["C-2", D, "Export Freight (case)", "air", None, "PKR", 1000, "Company Bank", None],
                        ["C-3", D, "Export Freight (case)", "sea", None, "PKR", 2000, "Company Bank", None]],
              comp_exp=[[D, IP, "AI Subscriptions (Claude, ChatGPT etc.)", "Claude", None, "PKR", 5600,
                         "Partner 2", None],
                        [D, IP, "Not a type", "x", None, "PKR", 1, "Cash", None]])
    plan, _, _ = logic.build(book, COMPANIES, {}, lambda a, b, d: 280, D, expense_kinds=kinds)
    assert plan.errors == ["Company Expenses row 3: 'Not a type' is not an Expense Type of the template"]

    def cc(title_part):
        entry = next(e for e in plan.entries if title_part in e["title"])
        return [l["cost_center"] for l in entry["lines"] if l["cost_center"]]

    assert cc("Case C-2: commission") == ["indent"]
    assert cc("Case C-3: sale") == ["case"]
    assert cc("Case C-2: Export Freight") == ["indent"]
    assert cc("Case C-3: Export Freight") == ["case"]
    assert cc("AI Subscriptions") == ["admin"]


def test_demo_rows_are_skipped():
    book = wb(cases=[["DEMO-IP-T1", IP, "Demo", "Trading", "PO", D, "INV", D, "PKR", 1, 1000, 0, None, "S", 500,
                      "Closed - Paid", None]],
              money=[["DEMO-IP-T1", D, "Customer Receipt", "Demo", "PKR", 1000, None, "Company Bank", None, None]],
              comp_exp=[[D, IP, "Miscellaneous", "x", None, "PKR", 10, "Cash", "DEMO"]], partners=[])
    plan, _, cases = logic.build(book, COMPANIES, {}, lambda a, b, d: 1, D)
    assert plan.errors == [] and plan.entries == [] and cases == {}


def test_auto_columns_do_not_change_row_key():
    a = {"Case No": "C-1", "Amount": 10, "Company (auto)": "X", "_row": 2}
    b = {"Case No": "C-1", "Amount": 10, "Company (auto)": "Y", "In Case Currency (auto)": 3, "_row": 9}
    assert logic.row_key("Case Expenses", a) == logic.row_key("Case Expenses", b)
