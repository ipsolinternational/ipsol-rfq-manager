import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _literal(module, name):
    tree = ast.parse((ROOT / module).read_text())
    node = next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == name)
    return ast.literal_eval(node.value)


def test_expense_types_map_to_existing_trading_accounts_and_cost_centers():
    types = _literal("services/accounting.py", "EXPENSE_TYPES")
    assert len(types) >= 25
    assert types["Office Rent"] == ("Office Rent", "admin")
    assert types["Export Freight (case)"] == ("Export Freight - Cost of Sales", "case")
    assert all(kind in ("admin", "case", "indent") for _, kind in types.values())
    spec = json.loads((ROOT / "ipsol_comms/doctype/expense_entry/expense_entry.json").read_text())
    options = next(f for f in spec["fields"] if f["fieldname"] == "expense_type")["options"].split("\n")
    assert options == list(types)
    assert spec["is_submittable"] == 1


def test_indent_order_and_commission_flow():
    spec = json.loads((ROOT / "ipsol_comms/doctype/indent_order/indent_order.json").read_text())
    fields = {f["fieldname"]: f for f in spec["fields"]}
    assert "Customer Paid Principal" in fields["status"]["options"]
    assert {"principal", "order_value", "commission_percent", "commission_amount", "sales_invoice"} <= set(fields)
    acc = (ROOT / "services/accounting.py").read_text()
    assert "The commission is invoiced once the principal confirms the customer has paid." in acc
    assert "Indenting Commission Income" in acc and 'kind == "indent"' not in acc.split("def _cost_center")[0]


def test_company_defaults_are_safe():
    acc = (ROOT / "services/accounting.py").read_text()
    # NIKEON stock accounting is only switched off while it has no ledger entries.
    assert 'not frappe.db.exists("GL Entry", {"company": company.name})' in acc
    assert '"enable_perpetual_inventory"] = 0' in acc and 'updates["cost_center"] = trading' in acc


def test_phase5_wiring():
    hooks = (ROOT / "hooks.py").read_text()
    for needle in ("commission_invoice_submitted", "daily_indent_refresh", "public/js/expense_entry.js",
                   "public/js/indent_order.js"):
        assert needle in hooks
    setup = (ROOT / "setup.py").read_text()
    assert "ensure_phase5()" in setup and "IPSOL Export Collection (Bank)" in setup
    rep = json.loads((ROOT / "ipsol_comms/report/case_profitability/case_profitability.json").read_text())
    assert rep["report_type"] == "Script Report"
