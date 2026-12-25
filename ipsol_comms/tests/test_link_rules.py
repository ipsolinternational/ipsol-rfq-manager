"""Linking by Opportunity/Quotation number and by same subject + participants."""
from importlib import util
from pathlib import Path
import sys
from types import SimpleNamespace


class Row(dict):
    __getattr__ = dict.get


def load(monkeypatch, get_all):
    fake = SimpleNamespace(get_all=get_all, db=SimpleNamespace(exists=lambda *a, **kw: False),
                           local=SimpleNamespace(), whitelist=lambda **kw: lambda fn: fn)
    monkeypatch.setitem(sys.modules, "frappe", fake)
    monkeypatch.setitem(sys.modules, "frappe.utils", SimpleNamespace(now_datetime=None, strip_html=str))
    spec = util.spec_from_file_location("link_rules", Path(__file__).parents[1] / "services/matching.py")
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_opportunity_and_quotation_numbers(monkeypatch):
    def get_all(doctype, filters=None, **kw):
        if doctype == "Opportunity":
            return [n for n in filters["name"][1] if n in {"CRM-OPP-2026-00108", "CRM-OPP-2026-00050"}]
        if doctype == "Quotation":
            return ["CRM-OPP-2026-00050"] if "SAL-QTN-2026-00007" in filters["name"][1] else []
        return []
    m = load(monkeypatch, get_all)
    # Subject wins over an older number quoted in the body.
    assert m.opportunities_by_number("Re: grade [crm-opp-2026-00108]", "old CRM-OPP-2026-00050") == \
        (["CRM-OPP-2026-00108"], True)
    assert m.opportunities_by_number("Re: offer", "see SAL-QTN-2026-00007") == (["CRM-OPP-2026-00050"], False)
    # Look-alikes and unknown numbers do not link.
    assert m.opportunities_by_number("XCRM-OPP-2026-00108", "CRM-OPP-2026-99999") == ([], False)


def test_normalized_subject(monkeypatch):
    m = load(monkeypatch, lambda *a, **kw: [])
    assert m.normalized_subject("RE: Fwd: RFQ Solid Bars  [CRM-OPP-2026-00108]") == "rfq solid bars"
    assert m.normalized_subject("AW: WG: RFQ Solid Bars") == "rfq solid bars"


def test_same_subject_needs_shared_customer_and_one_opportunity(monkeypatch):
    linked = {"m1": "CRM-OPP-2026-00108"}
    def get_all(doctype, filters=None, **kw):
        if doctype == "Communication":
            return [Row(name="m1", subject="RE: RFQ Solid Bars for machine shop", sender="buyer@ffc.com.pk",
                        recipients="crm@ngt-fzco.ae", cc=""),
                    Row(name="m2", subject="RFQ Solid Bars for machine shop", sender="other@x.com",
                        recipients="crm@ngt-fzco.ae", cc="")]
        if doctype == "IPSOL Conversation Link":
            return [linked[n] for n in filters["communication"][1] if n in linked]
        return []
    m = load(monkeypatch, get_all)
    reply = Row(name="new", subject="Re: RFQ Solid Bars for machine shop", sender="buyer@ffc.com.pk",
                recipients="proc@ngt-fzco.ae")
    assert m.same_subject_opportunity(reply, "NGT") == "CRM-OPP-2026-00108"
    stranger = Row(name="new2", subject="RFQ Solid Bars for machine shop", sender="nobody@else.com",
                   recipients="proc@ngt-fzco.ae")
    assert m.same_subject_opportunity(stranger, "NGT") is None
    short = Row(name="new3", subject="RE: Offer", sender="buyer@ffc.com.pk", recipients="x@ngt-fzco.ae")
    assert m.same_subject_opportunity(short, "NGT") is None


def test_supplier_mail_is_recognised(monkeypatch):
    def get_all(doctype, filters=None, **kw):
        return [Row(name="S1")] if doctype == "Supplier" and "sales@valves.com" in filters["email_id"][1] else []
    m = load(monkeypatch, get_all)
    assert m.is_supplier_mail(Row(sender="sales@valves.com", recipients="proc@ngt-fzco.ae"))
    assert not m.is_supplier_mail(Row(sender="buyer@ffc.com.pk", recipients="crm@ngt-fzco.ae"))
    assert not m.is_supplier_mail(Row(sender="ahmad.ali@ipsol-intl.com", recipients="crm@ngt-fzco.ae"))
