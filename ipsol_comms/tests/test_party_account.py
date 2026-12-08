import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_party_account_hooked_on_orders_and_invoices():
    hooks = (ROOT / "hooks.py").read_text()
    assert '_PARTY_ACC = "ipsol_comms.services.accounting.set_party_account"' in hooks
    for doctype in ("Sales Order", "Purchase Order", "Sales Invoice", "Purchase Invoice"):
        line = next(l for l in hooks.splitlines() if l.strip().startswith(f'"{doctype}": dict('))
        assert "_PARTY_ACC" in line, doctype


def test_workflow_has_single_send_for_approval():
    src = (ROOT / "setup.py").read_text()
    assert '"allowed": "Sales Manager"},\n    ]' not in src
    assert "_dedupe_workflow_actions" in src
    ast.parse(src)
