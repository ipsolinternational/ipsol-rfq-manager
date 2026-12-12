from pathlib import Path

from ipsol_comms.services.sender_policy import (
    NIKEON_PROCUREMENT_SENDER, IPSOL_PROCUREMENT_SENDER, required_rfq_sender, sender_allowed,
)

ROOT = Path(__file__).parents[2]


def test_nikeon_rfq_sender_applies_by_company_not_to_ipsol():
    assert required_rfq_sender("NIKEON GENERAL TRADING - FZCO") == NIKEON_PROCUREMENT_SENDER
    assert required_rfq_sender("NGT", "NGT") == NIKEON_PROCUREMENT_SENDER
    assert required_rfq_sender("IPSOL INTERNATIONAL (Pvt) Ltd", "IPSOL") == IPSOL_PROCUREMENT_SENDER
    assert not sender_allowed("NIKEON GENERAL TRADING FZCO", "NGT", "crm@ngt-fzco.ae")
    assert sender_allowed("NIKEON GENERAL TRADING FZCO", "NGT", "proc@ngt-fzco.ae")
    assert sender_allowed("IPSOL International", "IPSOL", "proc@ipsol-intl.com")
    assert not sender_allowed("IPSOL International", "IPSOL", "proc@ngt-fzco.ae")


def test_every_rfq_outbound_path_enforces_sender():
    dispatch = (ROOT / "ipsol_comms" / "services" / "dispatch.py").read_text()
    conversations = (ROOT / "ipsol_comms" / "services" / "conversations.py").read_text()
    ui = (ROOT / "ipsol_comms" / "public" / "js" / "rfq.js").read_text()
    assert 'required = required_company_rfq_sender(doc.company)' in dispatch
    assert 'if doctype == "Request for Quotation":' in dispatch
    assert 'stage=stage, sender=_sender_for_rfq(rfq)' in dispatch
    assert 'preferred_sender' in conversations
    assert 'default_sender_account' in ui
