"""Phase 0: each email is matched once, and parallel matches do not fail."""
from importlib import util
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


class Row(dict):
    __getattr__ = dict.get


class DuplicateEntryError(Exception):
    pass


class FakeCache:
    def __init__(self):
        self.store = {}

    def set_value(self, key, value, expires_in_sec=None):
        self.store[key] = value

    def get_value(self, key):
        return self.store.get(key)


def load_matcher(monkeypatch, fake):
    monkeypatch.setitem(sys.modules, "frappe", fake)
    monkeypatch.setitem(sys.modules, "frappe.utils",
                        SimpleNamespace(now_datetime=lambda: None, strip_html=lambda x: x,
                                        add_to_date=lambda *a, **kw: None))
    spec = util.spec_from_file_location("phase0_matching", Path(__file__).parents[1] / "services/matching.py")
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_fake(**overrides):
    cache = FakeCache()
    fake = SimpleNamespace(
        cache=lambda: cache, DuplicateEntryError=DuplicateEntryError,
        db=SimpleNamespace(exists=lambda *a, **kw: False), local=SimpleNamespace(),
        whitelist=lambda **kw: lambda fn: fn, get_all=lambda *a, **kw: [],
    )
    for key, value in overrides.items():
        setattr(fake, key, value)
    return fake


def test_backfill_recent_skips_already_matched_emails(monkeypatch):
    fake = make_fake(get_all=lambda doctype, **kw: [Row(name="MAIL-1"), Row(name="MAIL-2")])
    matcher = load_matcher(monkeypatch, fake)
    processed = []
    monkeypatch.setattr(matcher, "process_communication", lambda name, **kw: processed.append(name))

    matcher.mark_processed("MAIL-1")
    matcher.backfill_recent()
    assert processed == ["MAIL-2"]

    # Once matched, a later 5-minute run does no work for either email.
    matcher.mark_processed("MAIL-2")
    processed.clear()
    matcher.backfill_recent()
    assert processed == []


def test_ensure_link_reuses_link_created_by_parallel_worker(monkeypatch):
    existing = Row(name="KEY", state="Included")

    class Doc(Row):
        def insert(self, **kw):
            raise DuplicateEntryError("IPSOL Conversation Link", "KEY")

    def get_doc(arg, name=None):
        return Doc(arg) if isinstance(arg, dict) else existing

    fake = make_fake(get_doc=get_doc)
    matcher = load_matcher(monkeypatch, fake)
    link = matcher.ensure_link("MAIL-1", "Opportunity", "CRM-OPP-2026-00108", "IPSOL")
    assert link is existing


def test_ensure_link_still_raises_unexpected_errors(monkeypatch):
    class Doc(Row):
        def insert(self, **kw):
            raise ValueError("database down")

    fake = make_fake(get_doc=lambda arg, name=None: Doc(arg))
    matcher = load_matcher(monkeypatch, fake)
    with pytest.raises(ValueError):
        matcher.ensure_link("MAIL-1", "Opportunity", "CRM-OPP-2026-00108", "IPSOL")


def test_owner_rule_for_internal_team_emails(monkeypatch):
    """Owner's rule: From and To all ours -> internal; To blank with From and CC
    ours -> internal; any customer in To or CC -> customer conversation."""
    matcher = load_matcher(monkeypatch, make_fake())
    internal = matcher._internal_message
    assert internal(Row(sender="ahmad.ali@ipsol-intl.com", recipients="crm@ngt-fzco.ae"))
    assert internal(Row(sender="sales@ngt-fzco.ae", recipients="", cc="proc@ipsol-intl.com"))
    assert not internal(Row(sender="ahmad.ali@ipsol-intl.com", recipients="buyer@fauji.com.pk"))
    assert not internal(Row(sender="ahmad.ali@ipsol-intl.com", recipients="crm@ngt-fzco.ae",
                            cc="buyer@fauji.com.pk"))
    assert not internal(Row(sender="buyer@fauji.com.pk", recipients="crm@ngt-fzco.ae"))
