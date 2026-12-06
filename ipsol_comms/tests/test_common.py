import importlib.util
import sys
import types
from pathlib import Path

# Frappe isn't required to execute these pure helper contract tests.
frappe = types.ModuleType("frappe")
sys.modules.setdefault("frappe", frappe)
source = Path(__file__).parents[1] / "services" / "common.py"
spec = importlib.util.spec_from_file_location("ipsol_common_test", source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_token_match_exact_reference():
    assert module.token_match("RE: RFQ DM.27006 pipes", "DM.27006")
    assert module.token_match("RE: RFQ-2026-4500010", "4500010")
    assert not module.token_match("RFQ-2026-45000101", "4500010")
    assert not module.token_match("abc123xyz", "123")


def test_sender_domains():
    assert module.is_internal("Sales <manager@ipsol-intl.com>")
    assert module.is_internal("proc@ngt-fzco.ae")
    assert not module.is_internal("sales@supplier.com")
    assert not module.is_internal("fake@ipsol-intl.com.supplier.com")


def test_deterministic_key_and_addresses():
    assert module.key_for("a", "b") == module.key_for("a", "b")
    assert module.key_for("a", "b") != module.key_for("ab", "")
    assert module.addr_list('"Jane" <JANE@example.com>, jane@example.com') == ["jane@example.com"]
