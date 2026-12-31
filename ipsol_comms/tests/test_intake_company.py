"""Every emailed inquiry becomes a NIKEON case in USD (Ahmad, 1-Jan-2027)."""
from importlib import util
from pathlib import Path
import sys
from types import SimpleNamespace

IPSOL = "IPSOL INTERNATIONAL (PRIVATE) LIMITED"
NGT = "NIKEON GENERAL TRADING - FZCO"
MAILBOX_COMPANY = {"CRM IPSOL": IPSOL, "CRM NIKEON": NGT, "Personal": None}
CURRENCY = {IPSOL: "PKR", NGT: "AED"}


class Doc(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


def load_intake(monkeypatch):
    fake = SimpleNamespace(
        db=SimpleNamespace(get_value=lambda dt, name, field: MAILBOX_COMPANY.get(name), exists=lambda dt, name: True),
        get_cached_value=lambda dt, name, field: CURRENCY[name],
    )
    monkeypatch.setitem(sys.modules, "frappe", fake)
    spec = util.spec_from_file_location("intake_test", Path(__file__).parents[1] / "services/intake.py")
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def new_opportunity(mailbox):
    # A blank Opportunity starts with the system default company and currency.
    return Doc(company=IPSOL, currency="PKR", conversion_rate=1, custom_ipsol_received_via=mailbox)


def test_crm_nikeon_mail_creates_nikeon_opportunity_in_usd(monkeypatch):
    intake = load_intake(monkeypatch)
    doc = new_opportunity("CRM NIKEON")
    intake.set_company_from_mailbox(doc)
    assert doc.company == NGT
    assert doc.currency == "USD" and doc.conversion_rate == 3.6725


def test_ipsol_mailbox_inquiry_also_goes_to_nikeon(monkeypatch):
    intake = load_intake(monkeypatch)
    doc = new_opportunity("CRM IPSOL")
    intake.set_company_from_mailbox(doc)
    assert doc.company == NGT and doc.currency == "USD"


def test_manual_opportunities_are_untouched(monkeypatch):
    intake = load_intake(monkeypatch)
    manual = Doc(company=IPSOL, currency="PKR", conversion_rate=1)
    intake.set_company_from_mailbox(manual)
    assert manual == Doc(company=IPSOL, currency="PKR", conversion_rate=1)
