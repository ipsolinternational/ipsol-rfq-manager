"""Conversation policy and service-boundary regressions, runnable without Bench."""
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ipsol_rfq_manager.conversation_policy import (
    addresses, company_domain, is_internal, opposite_addresses,
    reference_matches, reply_recipients, scope_key,
)


class Record(dict):
    def __getattr__(self, key):
        return self.get(key)


class PolicyTests(unittest.TestCase):
    def test_parse_exact_email_not_display_name_or_domain_suffix(self):
        self.assertEqual(addresses('"Vendor" <A@Vendor.Example>', 'B@vendor.example'), {"a@vendor.example", "b@vendor.example"})
        self.assertTrue(is_internal('Staff <sales@ipsol-intl.com>'))
        self.assertFalse(is_internal('sales@ipsol-intl.com.attacker.example'))
        self.assertFalse(is_internal('ipsol-intl.com <vendor@example.com>'))
        self.assertFalse(is_internal(''))

    def test_reference_boundary_prevents_neighbouring_cases(self):
        self.assertTrue(reference_matches("RFQ-2026-123", "Re: [RFQ-2026-123] Offer"))
        self.assertTrue(reference_matches("ABC/2026/55", "Offer (ABC/2026/55)"))
        self.assertFalse(reference_matches("RFQ-2026-123", "RFQ-2026-1234"))
        self.assertFalse(reference_matches("123", "A123"))
        self.assertFalse(reference_matches("12", "12"))
        self.assertFalse(reference_matches("RFQ-12", "RFQ-12-REV1"))

    def test_reply_all_uses_only_current_message_participants(self):
        incoming = {"sent_or_received": "Received", "sender": "Vendor <vendor@example.com>", "recipients": "proc@ipsol-intl.com", "cc": "engineer@example.com"}
        self.assertEqual(reply_recipients(incoming, ["proc@ipsol-intl.com"]), ("vendor@example.com", ""))
        self.assertEqual(reply_recipients(incoming, ["proc@ipsol-intl.com"], True), ("vendor@example.com", "engineer@example.com"))
        sent = {"sent_or_received": "Sent", "sender": "proc@ipsol-intl.com", "recipients": "vendor@example.com", "cc": "engineer@example.com"}
        self.assertEqual(opposite_addresses(sent), {"vendor@example.com", "engineer@example.com"})

    def test_company_domain_does_not_guess_unknown_company(self):
        self.assertEqual(company_domain("IPSOL INTERNATIONAL"), "ipsol-intl.com")
        self.assertEqual(company_domain("NIKEON GENERAL TRADING"), "ngt-fzco.ae")
        self.assertIsNone(company_domain("Other Company"))

    def test_scoped_exclusions_do_not_cross_supplier_or_deal(self):
        keys = {scope_key("Request for Quotation", "RFQ1", "A"), scope_key("Request for Quotation", "RFQ1", "B"), scope_key("Request for Quotation", "RFQ2", "A"), scope_key("Opportunity", "RFQ1")}
        self.assertEqual(len(keys), 4)
        self.assertEqual(scope_key("Opportunity", "OP1"), scope_key("Opportunity", "OP1"))


class ScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fake = types.ModuleType("frappe")
        fake.whitelist = lambda *args, **kwargs: lambda fn: fn
        fake.get_meta = Mock()
        fake.has_permission = Mock(return_value=True)
        fake.db = types.SimpleNamespace(exists=Mock(return_value=False), get_value=Mock())
        fake.utils = types.ModuleType("frappe.utils")
        fake.utils.cint = lambda n: int(n or 0)
        fake.utils.getdate = lambda date: str(date)[:10]
        fake.utils.today = lambda: "2026-12-04"
        fake.utils.sanitize_html = lambda value: value
        fake.throw = lambda message: (_ for _ in ()).throw(ValueError(message))
        cls.fake = fake
        path = Path(__file__).parents[1] / "ipsol_rfq_manager/unified_conversations.py"
        spec = importlib.util.spec_from_file_location("_conversation_service_under_test", path)
        module = importlib.util.module_from_spec(spec)
        # Restore all global modules immediately after loading. Other tests may
        # load their own Frappe boundary double without contaminating this one.
        with patch.dict(sys.modules, {"frappe": fake, "frappe.utils": fake.utils}):
            spec.loader.exec_module(module)
        cls.service = module

    def setUp(self):
        self.fake.db.exists.reset_mock(return_value=True, side_effect=True)
        self.fake.db.exists.return_value = False
        self.fake.has_permission.return_value = True
        self.rfq = Record(doctype="Request for Quotation", name="RFQ1", company="IPSOL", suppliers=[Record(supplier="A", email_id="a@vendor.example", ipsol_communication="OUT-A"), Record(supplier="B", email_id="b@vendor.example", ipsol_communication="OUT-B")])
        self.ctx = {"doc": self.rfq, "docs": {("Request for Quotation", "RFQ1"): self.rfq}, "side": "supplier", "supplier": "A", "company": "IPSOL", "root": ("Request for Quotation", "RFQ1"), "scope": "scope", "addresses": {"a@vendor.example"}}

    def mail(self, **kwargs):
        return Record(name="MAIL1", reference_doctype="Request for Quotation", reference_name="RFQ1", sender="a@vendor.example", recipients="proc@ipsol-intl.com", sent_or_received="Received", **kwargs)

    def test_supplier_exact_address_and_explicit_link_boundaries(self):
        self.assertTrue(self.service._belongs(self.ctx, self.mail(), {}))
        msg = self.mail(custom_rfq_supplier="B")
        self.assertFalse(self.service._belongs(self.ctx, msg, {}))
        msg = self.mail()
        msg["sender"] = "another@vendor.example"
        self.assertFalse(self.service._belongs(self.ctx, msg, {}))

    def test_shared_supplier_email_requires_explicit_assignment(self):
        self.rfq.suppliers[1]["email_id"] = "a@vendor.example"
        self.assertFalse(self.service._belongs(self.ctx, self.mail(), {}))
        self.assertTrue(self.service._belongs(self.ctx, self.mail(custom_rfq_supplier="A"), {}))

    def test_exclusion_wins_over_native_reference(self):
        links = {"MAIL1": Record(state="Excluded")}
        self.assertFalse(self.service._belongs(self.ctx, self.mail(), links))
        self.assertTrue(self.service._belongs(self.ctx, self.mail(), {}))

    def test_company_marker_cannot_override_scope(self):
        self.assertFalse(self.service._belongs(self.ctx, self.mail(ipsol_company="NIKEON"), {}))
        self.assertFalse(self.service._belongs(self.ctx, self.mail(ipsol_company="NIKEON"), {"MAIL1": Record(state="Included")}))

    def test_customer_context_rejects_supplier_email_even_explicit_include(self):
        customer = {**self.ctx, "side": "customer", "supplier": None}
        self.assertFalse(self.service._belongs(customer, self.mail(), {"MAIL1": Record(state="Included")}))

    def test_companyless_lead_stays_direct_only(self):
        lead = Record(doctype="Lead", name="LEAD1")
        result = self.service._discover(lead)
        self.assertEqual(result, {("Lead", "LEAD1"): lead})

    def test_today_uses_actual_communication_date_and_dedicated_side_read(self):
        rows = [Record(name="A", sent_or_received="Received", sender="a@vendor.example", communication_date="2026-12-04 12:00", creation="2026-12-03 12:00", custom_rfq_read=0, custom_customer_read=1), Record(name="B", sent_or_received="Received", sender="proc@ipsol-intl.com", communication_date="2026-12-04", creation="2026-12-04"), Record(name="C", sent_or_received="Sent", sender="proc@ipsol-intl.com", communication_date="2026-12-04", creation="2026-12-04"), Record(name="D", sent_or_received="Received", sender="b@vendor.example", communication_date="2026-12-04", creation="2026-12-04", excluded=True)]
        self.assertEqual(self.service._counts(rows, "supplier"), {"unread": 1, "today": 1, "last_received": "2026-12-04 12:00"})
        self.assertEqual(self.service._counts(rows, "customer")["unread"], 0)

    def test_wrong_company_legacy_opportunity_field_is_rejected(self):
        other = Record(company="NIKEON")
        with patch.object(self.fake.db, "exists", return_value=True), patch.object(self.fake, "get_doc", return_value=other, create=True):
            msg = Record(name="MAIL1", reference_doctype="Quotation", reference_name="Q-OTHER", custom_deal_opportunity="OP1", recipients="proc@ngt-fzco.ae", sent_or_received="Received")
            ctx = {**self.ctx, "docs": {("Opportunity", "OP1"): Record()}, "side": "customer", "supplier": None, "root": ("Opportunity", "OP1")}
            self.assertFalse(self.service._belongs(ctx, msg, {}))


    def test_500_supplier_tiles_batch_headers_and_include_supplier_quote_replies(self):
        rfq = Record(doctype="Request for Quotation", name="RFQ1", company="IPSOL", check_permission=Mock(), suppliers=[Record(supplier=f"V{n}", email_id=f"v{n}@vendor.example") for n in range(500)])
        rfq_messages = [Record(name=f"MAIL{n}", reference_doctype="Request for Quotation", reference_name="RFQ1", sender=f"v{n}@vendor.example", recipients="proc@ipsol-intl.com", sent_or_received="Received", communication_date="2026-12-04", creation="2026-12-04") for n in range(500)]
        sq_message = Record(name="SQ-MAIL", reference_doctype="Supplier Quotation", reference_name="SQ1", sender="v0@vendor.example", recipients="proc@ipsol-intl.com", sent_or_received="Received", communication_date="2026-12-04", creation="2026-12-04")
        def get_list(dt, **kwargs):
            if dt == "Supplier":
                return [Record(name=f"V{n}") for n in range(500)]
            if dt == "Supplier Quotation":
                return [Record(name="SQ1", supplier="V0", docstatus=1)]
            if dt == "Communication":
                return rfq_messages if kwargs["filters"].get("reference_doctype") == "Request for Quotation" else [sq_message]
            return []
        def get_all(dt, **kwargs):
            return ["SQ1"] if dt == "Supplier Quotation Item" else []
        with patch.object(self.fake, "get_doc", return_value=rfq, create=True) as get_doc, patch.object(self.fake, "get_meta", return_value=Record(has_field=lambda field: True)), patch.object(self.fake, "get_list", side_effect=get_list, create=True) as list_query, patch.object(self.fake, "get_all", side_effect=get_all, create=True):
            tiles = self.service._supplier_tiles("RFQ1")
        self.assertEqual(len(tiles), 500)
        self.assertEqual(tiles[0]["counts"]["unread"], 2)
        self.assertEqual(sum(tile["counts"]["unread"] for tile in tiles), 501)
        get_doc.assert_called_once_with("Request for Quotation", "RFQ1")
        self.assertLessEqual(list_query.call_count, 6)
        for query in list_query.call_args_list:
            if query.args[0] == "Communication":
                self.assertNotIn("content", query.kwargs["fields"])


class CounterTests(unittest.TestCase):
    def test_stale_form_save_preserves_server_counters_and_business_edits(self):
        fake = types.ModuleType("frappe")
        utils = types.ModuleType("frappe.utils")
        utils.cint = lambda value: int(value or 0)
        path = Path(__file__).parents[1] / "ipsol_rfq_manager/customer_counters.py"
        spec = importlib.util.spec_from_file_location("_preserve_counters_under_test", path)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"frappe": fake, "frappe.utils": utils}):
            spec.loader.exec_module(module)
        previous = Record(custom_unread_emails=8, custom_emails_today=10, custom_supplier_unread=4, custom_last_email_received="2026-12-04")
        current = Record(custom_unread_emails=0, custom_emails_today=1, custom_supplier_unread=0, custom_last_email_received=None, customer_name="Staff edited name")
        current["meta"] = Record(has_field=lambda field: True)
        current["get_doc_before_save"] = lambda: previous
        current["set"] = current.__setitem__
        module.preserve_counters(current)
        self.assertEqual(current.custom_unread_emails, 8)
        self.assertEqual(current.custom_supplier_unread, 4)
        self.assertEqual(current.customer_name, "Staff edited name")

    def test_same_email_linked_to_two_rfqs_is_counted_once_at_opportunity(self):
        fake = types.ModuleType("frappe")
        fake.get_meta = lambda dt: Record(fields=[Record(fieldtype="Link", options="Opportunity", fieldname="opportunity")], has_field=lambda field: True)
        fake.db = Record(get_value=lambda *args: "IPSOL")
        fake.get_all = lambda dt, **kwargs: ["RFQ1", "RFQ2"] if dt == "Request for Quotation" else []
        utils = types.ModuleType("frappe.utils")
        utils.cint = lambda value: int(value or 0)
        source = types.ModuleType("ipsol_rfq_manager.unified_conversations")
        source.context = Mock()
        source._all_headers = Mock()
        source._supplier_tiles = lambda rfq, **kwargs: [{"counts": {"unread": 2, "today": 2, "last_received": "2026-12-04"}, "unread_names": ["SHARED-MAIL", rfq + "-MAIL"]}]
        path = Path(__file__).parents[1] / "ipsol_rfq_manager/customer_counters.py"
        spec = importlib.util.spec_from_file_location("_conversation_counters_under_test", path)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"frappe": fake, "frappe.utils": utils, source.__name__: source}):
            spec.loader.exec_module(module)
            with patch.object(module, "_write") as write:
                self.assertEqual(module._supplier_total(["OP1"]), 3)
                self.assertEqual(write.call_count, 2)


if __name__ == "__main__":
    unittest.main()
