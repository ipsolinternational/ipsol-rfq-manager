from importlib import util
from pathlib import Path
import sys
from types import SimpleNamespace



class Row(dict):
    __getattr__ = dict.get


def test_opportunity_matching_and_intake(monkeypatch):
    saved = Row(name="OPP-110", custom_customer_rfq_number="29586")
    stored = []
    def get_all(doctype, filters, **kwargs):
        if doctype == "Opportunity":
            return [saved] if "29586" in filters["custom_customer_rfq_number"][1] else []
        if doctype == "Communication":
            assert "initial@example.com" in filters["message_id"][1]
            return ["opening"]
        if doctype == "IPSOL Conversation Link":
            assert "opening" in filters["communication"][1]
            return [Row(scope_doctype="Opportunity", scope_name=saved.name, company="IPSOL")]
        return []
    fake = SimpleNamespace(get_all=get_all, db=SimpleNamespace(exists=lambda *a: False,
        set_value=lambda *a, **kw: stored.append(a)), local=SimpleNamespace(),
        whitelist=lambda **kw: lambda fn: fn)
    monkeypatch.setitem(sys.modules, "frappe", fake)
    monkeypatch.setitem(sys.modules, "frappe.utils", SimpleNamespace(now_datetime=None, strip_html=None))
    spec = util.spec_from_file_location("routing_test", Path(__file__).parents[1]/"services/matching.py")
    matcher = util.module_from_spec(spec)
    spec.loader.exec_module(matcher)
    from ipsol_comms.services.common import INTERNAL_DOMAINS
    for sender in INTERNAL_DOMAINS:
        for recipient in INTERNAL_DOMAINS:
            msg = Row(sender="user@" + sender, recipients="sales@" + recipient + ";crm@" + sender)
            assert matcher._internal_message(msg)
            msg.update(cc=msg.recipients, recipients="")
            assert matcher._internal_message(msg)
            msg["cc"] = "buyer@example.com"
            assert not matcher._internal_message(msg)
    for subject, body, found in [
            ("RFQ SOV. 29586", "", True), ("Updated drawings", "SOV/29586", True),
            ("RFQ 295860", "", False), ("SCM/Mech/1248004968", "", False)]:
        matches = matcher._reference_candidates("IPSOL", Row(), subject + " " + body, subject)
        assert bool(matches["Opportunity"]) == found
    assert matcher._linked_parents(Row(in_reply_to="<initial@example.com>"))[0].scope_name == saved.name
    msg = Row(name="opening", flags=Row(in_receive=True), communication_medium="Email",
              sent_or_received="Received", reference_doctype="Opportunity", reference_name=saved.name)
    matcher.remember_new_opportunity(saved)
    matcher.capture_creation_email(msg)
    matcher.capture_creation_email(msg)
    assert stored == [("Opportunity", saved.name, "custom_ipsol_creation_email", "opening")]


def test_cross_company_cc_only_email_with_existing_rfq(monkeypatch):
    message = Row(name="email", sender="Ahmad <ahmad.ali@ipsol-intl.com>",
                  recipients="", cc="crm@ngt-fzco.ae", subject="RFQ SOV 29586",
                  communication_medium="Email", sent_or_received="Received",
                  reference_doctype="Request for Quotation", reference_name="RFQ")
    rfq = Row(name="RFQ")
    companies = {"RFQ": "NGT", "OPP": "IPSOL"}
    accounts = [Row(email_id="crm@ipsol-intl.com", company="IPSOL"),
                Row(email_id="crm@ngt-fzco.ae", company="NGT")]
    def sql(query, params, **kwargs):
        assert set(params["companies"]) == {"NGT", "IPSOL"}
        return [Row(name="OPP", custom_customer_rfq_number="SOV 29586")]
    fake = SimpleNamespace(db=SimpleNamespace(exists=lambda *a: True,
        get_value=lambda dt, name, field: companies[name], sql=sql),
        get_doc=lambda dt, name: message if dt == "Communication" else rfq,
        get_all=lambda dt, **kw: accounts, whitelist=lambda **kw: lambda fn: fn,
        cache=lambda: SimpleNamespace(set_value=lambda *a, **kw: None))
    monkeypatch.setitem(sys.modules, "frappe", fake)
    monkeypatch.setitem(sys.modules, "frappe.utils", SimpleNamespace(now_datetime=None, strip_html=str))
    spec = util.spec_from_file_location("cross_company_test", Path(__file__).parents[1]/"services/matching.py")
    matcher = util.module_from_spec(spec)
    spec.loader.exec_module(matcher)
    monkeypatch.setattr(matcher, "email_company", lambda msg: "NGT")
    monkeypatch.setattr(matcher, "_identify_supplier", lambda *a: (None, False))
    links = []
    def record(*args):
        links.append(args)
        return Row(state="Included")
    monkeypatch.setattr(matcher, "ensure_link", record)
    matcher.process_communication(message.name, recount_scopes=set())
    assert any(args[1:4] == ("Opportunity", "OPP", "IPSOL") and
               args[6:8] == ("Included", True) for args in links)
    assert any(args[1:4] == ("Request for Quotation", "RFQ", "NGT") for args in links)
