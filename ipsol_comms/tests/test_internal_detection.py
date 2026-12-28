"""Internal-vs-customer detection: company domains, staff users and settings."""
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace


class Cache:
    def __init__(self):
        self.store = {}

    def get_value(self, key):
        return self.store.get(key)

    def set_value(self, key, value, expires_in_sec=None):
        self.store[key] = value

    def delete_value(self, key):
        self.store.pop(key, None)


def load_common(monkeypatch, settings="", staff=()):
    cache = Cache()
    fake = SimpleNamespace(
        cache=lambda: cache,
        db=SimpleNamespace(get_single_value=lambda dt, field: settings),
        get_all=lambda dt, **kw: list(staff),
    )
    monkeypatch.setitem(sys.modules, "frappe", fake)
    source = Path(__file__).parents[1] / "services" / "common.py"
    spec = importlib.util.spec_from_file_location("ipsol_common_internal", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_company_domains_are_internal(monkeypatch):
    common = load_common(monkeypatch)
    assert common.is_internal("Ahmad <ahmad.ali@ipsol-intl.com>")
    assert common.is_internal("crm@ngt-fzco.ae")
    assert not common.is_internal("buyer@fauji.com.pk")


def test_staff_user_personal_address_is_internal(monkeypatch):
    common = load_common(monkeypatch, staff=["Waseem.Personal@gmail.com"])
    assert common.is_internal("Waseem <waseem.personal@gmail.com>")
    assert not common.is_internal("someone.else@gmail.com")


def test_extra_domains_and_addresses_from_settings(monkeypatch):
    common = load_common(monkeypatch, settings="@sister-co.com\nagent@partner.ae")
    assert common.is_internal("ops@sister-co.com")
    assert common.is_internal("agent@partner.ae")
    assert not common.is_internal("other@partner.ae")
    # Every address must be ours: a customer in the list makes it external.
    assert not common.is_internal("ops@sister-co.com, buyer@customer.com")


def load_group(monkeypatch, share):
    fake = SimpleNamespace(
        cache=lambda: Cache(),
        db=SimpleNamespace(get_single_value=lambda dt, field: share),
        get_all=lambda dt, **kw: ["IPSOL INTERNATIONAL (PRIVATE) LIMITED", "NIKEON GENERAL TRADING - FZCO"]
            if dt == "Company" else [],
    )
    monkeypatch.setitem(sys.modules, "frappe", fake)
    source = Path(__file__).parents[1] / "services" / "common.py"
    spec = importlib.util.spec_from_file_location("ipsol_common_group", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ipsol_and_nikeon_share_conversations_by_default(monkeypatch):
    for share in (None, 1, "1"):
        common = load_group(monkeypatch, share)
        assert common.same_company_group("NIKEON GENERAL TRADING - FZCO", "IPSOL INTERNATIONAL (PRIVATE) LIMITED")
    common = load_group(monkeypatch, 0)
    assert not common.same_company_group("NIKEON GENERAL TRADING - FZCO", "IPSOL INTERNATIONAL (PRIVATE) LIMITED")
    assert common.same_company_group("NIKEON GENERAL TRADING - FZCO", "NIKEON GENERAL TRADING - FZCO")
    assert not common.same_company_group("NIKEON GENERAL TRADING - FZCO", None)
