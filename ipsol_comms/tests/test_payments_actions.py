import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_quick_payment_is_simple_and_creates_payment_entry():
    spec = json.loads((ROOT / "ipsol_comms/doctype/quick_payment/quick_payment.json").read_text())
    fields = {f["fieldname"]: f for f in spec["fields"]}
    assert fields["payment_type"]["options"] == "Receive from Customer\nPay Supplier"
    assert set(fields["against_doctype"]["options"].split("\n")) == {"Sales Order", "Sales Invoice",
                                                                    "Purchase Order", "Purchase Invoice"}
    assert spec["is_submittable"] == 1
    src = (ROOT / "services/payments.py").read_text()
    assert "get_payment_entry(doc.against_doctype" in src and "pe.submit()" in src
    # receipts with bank charges: customer credited gross, bank net
    assert "flt(doc.amount) + charges" in src


def test_every_payment_updates_order_tracking():
    hooks = (ROOT / "hooks.py").read_text()
    assert hooks.count("payments.payment_entry_changed") == 2
    src = (ROOT / "services/payments.py").read_text()
    for needle in ('"Advance Payment"', '"CAD Collection"', '"Letter of Credit"', '"Indent Order"'):
        assert needle in src


def test_action_center_covers_the_whole_flow():
    src = (ROOT / "services/actions.py").read_text()
    for needle in ("Submit offer to", "Send RFQ to suppliers", "Case stuck at", "Approve quotation",
                   "Place purchase order", "Delivery due", "Chase", "Collect payment", "CAD unpaid",
                   "LC ", "Raise commission invoice", "Offer expired"):
        assert needle in src, needle
    hooks = (ROOT / "hooks.py").read_text()
    tree = ast.parse(hooks)
    node = next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "scheduler_events")
    assert [k.value for k in node.value.keys].count("cron") == 1
    assert "actions.daily_digest" in hooks and "actions.close_paid_cases" in hooks
    shared = (ROOT / "public/js/shared.js").read_text()
    assert "actions.badge" in shared and 'frappe.set_route("action-center")' in shared
    page = json.loads((ROOT / "ipsol_comms/page/action_center/action_center.json").read_text())
    assert page["name"] == "action-center"
