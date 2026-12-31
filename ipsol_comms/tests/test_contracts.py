import ast
import json
from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_required_doctypes_and_field_mappings():
    root = ROOT / "ipsol_comms" / "ipsol_comms" / "doctype"
    names = {json.loads(p.read_text())["name"] for p in root.rglob("*.json")}
    assert names == {"IPSOL Comms Settings", "IPSOL Supplier Group Row", "IPSOL Conversation Link",
                     "IPSOL Email Seen", "IPSOL Email Delivery", "IPSOL Email Backfill",
                     "Trade File", "IPSOL Case Status Log", "Costing Sheet", "IPSOL Costing Line",
                     "IPSOL Costing Offer", "Letter of Credit", "IPSOL LC Document", "CAD Collection",
                     "Advance Payment", "Shipment File", "IPSOL Shipment Item", "IPSOL Shipment Package",
                     "Expense Entry", "Indent Order", "Quick Payment",
                     "Outreach Settings", "IPSOL Outreach Caller Rule", "Outreach Account", "IPSOL Outreach Call",
                     "IPSOL Accounting Import", "IPSOL Supplier Import", "PCT Code", "Landed Cost Settings",
                     "Landed Cost Template", "Landed Cost Charge", "Landed Cost Sheet", "Landed Cost Line",
                     "Marketing Settings", "Marketing Campaign", "Customer Visit", "Customer Visit Person",
                     "Customer Visit Project", "Marketing Bulletin", "Marketing Bulletin Item",
                     "Marketing Bulletin Customer", "Marketing Bulletin Recipient", "IPSOL Supplier Lookup",
                     "IPSOL Shipment Document", "IPSOL Agent Question"}
    setup = ast.parse((ROOT / "ipsol_comms" / "setup.py").read_text())
    text = (ROOT / "ipsol_comms" / "setup.py").read_text()
    for legacy in ("custom_customer_rfq_number", "custom_customer_email_threads",
                   "custom_supplier_email_threads", "custom_unread_emails", "custom_emails_today",
                   "custom_rfq_supplier", "custom_deal_opportunity"):
        assert legacy in text
    assert "if existing:" in text and "existing.fieldtype != kind" in text
    assert "delete_doc" not in text


def test_portal_user_creation_never_called():
    source = (ROOT / "ipsol_comms" / "rfq_extension.py").read_text()
    assert "def send_to_supplier(self):" in source
    tree = ast.parse(source)
    method = next(node for node in tree.body if isinstance(node, ast.ClassDef) for node in node.body
                  if isinstance(node, ast.FunctionDef) and node.name == "send_to_supplier")
    assert not any(isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and
                   x.func.attr == "send_to_supplier" for x in ast.walk(method))
    assert 'queue_rfq(self.name)' in source
    delivery = (ROOT / "ipsol_comms" / "services" / "dispatch.py").read_text()
    assert 'make(doctype=delivery.reference_doctype' in delivery
    assert 'def schedule_reminders():' in delivery
    assert 'def _has_supplier_reply(' in delivery


def test_required_screens_and_vendor_actions():
    js = (ROOT / "ipsol_comms" / "public" / "js" / "shared.js").read_text()
    # v0.4 RFQ supplier panel actions (replaces the v0.2 stacked tiles).
    for action in ("Change supplier groups", "Other status", "Mark quotation received",
                   "Not our product", "Send reminder now", "Reply all", "Forward",
                   "Show external images", "Quotation"):
        assert action in js or action in (ROOT / "ipsol_comms" / "services" / "suppliers.py").read_text()
    assert 'sandbox' in js and 'srcdoc' in js


def test_dispatch_ui_and_strict_zero_reply_reminders():
    source = (ROOT / "ipsol_comms" / "services" / "dispatch.py").read_text()
    frontend = (ROOT / "ipsol_comms" / "public" / "js" / "shared.js").read_text()
    assert 'if _has_supplier_reply(delivery.rfq, delivery.supplier' in source
    assert 'custom_ipsol_hold_reminders' in source
    assert 'custom_ipsol_response_status or "Awaiting Reply") not in' not in source
    assert '"Error", "Rejected"' in source
    assert '"Sending status"' in frontend and "Remind all awaiting" in frontend
    assert 'sending_enabled' in source


def test_read_state_is_shared_by_team():
    src = (ROOT / "ipsol_comms/services/conversations.py").read_text()
    assert 'IPSOL Email Seen", filters={"user"' not in src
    assert "unread again for everyone" in src
    assert "seen.user == frappe.session.user" not in (ROOT / "ipsol_comms/services/personal_list.py").read_text()
