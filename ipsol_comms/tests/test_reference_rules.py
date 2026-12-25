"""Offline contract tests of exact matching rules and production-facing UI invariants."""
from pathlib import Path

from ipsol_comms.services.reference_rules import (
    extract_reference_tokens, forwarded_original_sender,
    reference_present, rfq_reference_variants,
    supplier_by_identity, supplier_by_unique_domain,
)

ROOT = Path(__file__).parents[2]


def test_full_rfq_name_and_numeric_reference_searchable():
    msg = "Re: RFQ-2026-4500010 valves and flanges"
    assert "RFQ-2026-4500010" in extract_reference_tokens(msg)
    assert "4500010" in extract_reference_tokens(msg)
    assert reference_present(msg, "4500010")
    assert not reference_present("RFQ-2026-45000101", "4500010")
    assert "4500010" in rfq_reference_variants("PUR-RFQ-2026-4500010", "4500010")


def test_customer_reference_with_dot_slash_and_space():
    assert reference_present("Re: DM.27201/ABC customer clarification", "DM.27201/ABC")
    assert reference_present("Customer RFQ 2026 A", "RFQ 2026 A")
    assert not reference_present("DM.272010", "DM.27201")


def test_internal_forwarded_original_email_address():
    text = ("-------- Forwarded message --------\n"
            "From: Customer Services <buyer@customer.com>\n"
            "To: manager@ipsol-intl.com\nSubject: RFQ DM.27201")
    assert forwarded_original_sender(text, "Fwd: RFQ DM.27201") == "buyer@customer.com"
    assert forwarded_original_sender("Please contact buyer@customer.com", "RFQ") is None
    assert forwarded_original_sender("Forwarded message From: buyer@customer.com To: sales@ipsol-intl.com", "Fwd: RFQ") == "buyer@customer.com"


def test_supplier_match_cannot_guess_shared_address_or_public_provider_domain():
    addresses = {"Supplier A": {"quotes@valves.it"}, "Supplier B": {"quotes@valves.it"}}
    assert supplier_by_identity(["quotes@valves.it"], addresses) == (None, True)
    assert supplier_by_unique_domain("roger@valves.it", addresses) is None
    assert supplier_by_unique_domain("other@gmail.com", {"Supplier A": {"sales@gmail.com"}}) is None
    assert supplier_by_unique_domain("sales2@pipes.it", {"Supplier A": {"sales@pipes.it"}}) == "Supplier A"


def test_erpnext_native_list_indicators_not_overwritten():
    for file in ("opportunity_list.js", "rfq_list.js"):
        source = (ROOT / "ipsol_comms" / "public" / "js" / file).read_text()
        assert "settings.get_indicator =" not in source
        assert "s.get_indicator =" not in source
        assert "custom_unread_emails" in source


def test_existing_reference_fields_and_rfq_background_hooks_present():
    matching = (ROOT / "ipsol_comms" / "services" / "matching.py").read_text()
    hooks = (ROOT / "ipsol_comms" / "hooks.py").read_text()
    assert "def request_backfill(" in matching
    assert "def backfill_document(" in matching
    assert "def on_rfq_change(" in matching
    assert "on_update_after_submit" in hooks
    assert "No native Supplier Portal" not in hooks


def test_multigroup_and_countries_limits():
    source = (ROOT / "ipsol_comms" / "services" / "suppliers.py").read_text()
    assert "len(groups) > 11" in source
    assert "len(countries) > 260" in source
    assert "len(groups) != len(set(groups))" in source


def test_forwarded_customer_copy_excludes_internal_cover_note():
    from ipsol_comms.services.reference_rules import forwarded_customer_excerpt
    cover = "Internal margin is 15%.\n--- Forwarded message ---\nFrom: buyer@ffc.example\nPlease quote."
    sender, body = forwarded_customer_excerpt(cover, "Fwd: inquiry")
    assert sender == "buyer@ffc.example"
    assert "Please quote" in body
    assert "margin" not in body
    assert forwarded_customer_excerpt("Internal team discussion only", "Fwd: RFQ") == (None, "")


def test_rfq_number_variants_and_customer_reference_punctuation():
    from ipsol_comms.services.reference_rules import extract_reference_tokens, rfq_reference_variants
    refs = rfq_reference_variants("RFQ-2026-4500013")
    assert refs == ["RFQ-2026-4500013", "4500013"]
    assert "SCM/Mech/1248004968" in extract_reference_tokens("Our ref: SCM/Mech/1248004968.")
    assert reference_present("Please clarify against 4500013.", refs[1])
    assert not reference_present("Purchase item 45000130", refs[1])
