"""Emailed inquiries take the company (and currency) of the receiving mailbox."""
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
        db=SimpleNamespace(get_value=lambda dt, name, field: MAILBOX_COMPANY.get(name)),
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


def test_crm_nikeon_mail_creates_nikeon_opportunity_in_aed(monkeypatch):
    intake = load_intake(monkeypatch)
    doc = new_opportunity("CRM NIKEON")
    intake.set_company_from_mailbox(doc)
    assert doc.company == NGT
    assert doc.currency == "AED" and doc.conversion_rate == 1


def test_crm_ipsol_mail_stays_ipsol(monkeypatch):
    intake = load_intake(monkeypatch)
    doc = new_opportunity("CRM IPSOL")
    intake.set_company_from_mailbox(doc)
    assert doc.company == IPSOL and doc.currency == "PKR"


def test_manual_or_unmapped_opportunities_are_untouched(monkeypatch):
    intake = load_intake(monkeypatch)
    manual = Doc(company=NGT, currency="USD", conversion_rate=3.67)
    intake.set_company_from_mailbox(manual)
    assert manual == Doc(company=NGT, currency="USD", conversion_rate=3.67)
    unmapped = new_opportunity("Personal")
    intake.set_company_from_mailbox(unmapped)
    assert unmapped.company == IPSOL
