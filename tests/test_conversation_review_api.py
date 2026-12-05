"""Read-only rich conversation views and bounded mutation/compose regressions."""
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

from ipsol_rfq_manager.conversation_policy import conversation_section, forwarded_customer, reply_recipients


class Record(dict):
    def __getattr__(self, key):
        return self.get(key)


class ConversationReviewAPITests(unittest.TestCase):
    def setUp(self):
        self.frappe = types.ModuleType("frappe")
        self.frappe.whitelist = lambda *args, **kwargs: lambda fn: fn
        self.frappe.throw = lambda message: (_ for _ in ()).throw(ValueError(message))
        self.frappe.session = Record(user="buyer@ipsol-intl.com")
        self.frappe.has_permission = Mock(return_value=True)
        self.frappe.get_meta = Mock(return_value=Record(has_field=lambda name: True))
        self.frappe.get_doc = Mock(side_effect=lambda dt, name: self.mail[name])
        self.frappe.get_list = Mock(side_effect=self.get_list)
        self.frappe.get_all = Mock(side_effect=self.get_all)
        self.frappe.db = Record(set_value=Mock(), exists=Mock(return_value=False))
        utils = types.ModuleType("frappe.utils")
        utils.cint = lambda n: int(n or 0)
        utils.getdate = lambda value: str(value)[:10]
        utils.today = lambda: "2026-12-05"
        utils.sanitize_html = lambda value: value
        self.frappe.utils = utils
        counter = types.ModuleType("ipsol_rfq_manager.customer_counters")
        counter.queue_context = Mock()
        self.queue_context = counter.queue_context
        self.modules = patch.dict(sys.modules, {"frappe": self.frappe, "frappe.utils": utils, counter.__name__: counter})
        self.modules.start()
        self.addCleanup(self.modules.stop)
        spec = importlib.util.spec_from_file_location("_conversation_review_service", Path(__file__).parents[1] / "ipsol_rfq_manager/unified_conversations.py")
        self.service = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.service)
        self.doc = Record(doctype="Opportunity", name="OP1", company="IPSOL", custom_customer_rfq_number="DM.27006", check_permission=Mock())
        self.ctx = {"doc": self.doc, "docs": {("Opportunity", "OP1"): self.doc}, "side": "customer", "supplier": None, "company": "IPSOL", "root": ("Opportunity", "OP1"), "scope": "scope", "addresses": {"customer@example.com"}}
        self.context_patch = patch.object(self.service, "context", return_value=self.ctx)
        self.context_patch.start()
        self.addCleanup(self.context_patch.stop)
        self.links_patch = patch.object(self.service, "_links", return_value={})
        self.links_patch.start()
        self.addCleanup(self.links_patch.stop)
        self.mail = {}
        self.files = []
        self.accounts = [Record(name="IPSOL Sales", email_id="sales@ipsol-intl.com", ipsol_company="IPSOL", signature="<p>Sales Team</p>"), Record(name="NIKEON Sales", email_id="sales@ngt-fzco.ae", ipsol_company="NIKEON", signature="Private NIKEON signature")]
        self.assigned = [Record(email_account="IPSOL Sales", email_id="sales@ipsol-intl.com"), Record(email_account="NIKEON Sales", email_id="sales@ngt-fzco.ae")]

    def get_list(self, dt, **kwargs):
        if dt == "File":
            names = kwargs["filters"]["attached_to_name"][1]
            return [file for file in self.files if file.attached_to_name in names]
        return []

    def get_all(self, dt, **kwargs):
        if dt == "User Email":
            self.assertEqual(kwargs["filters"]["parent"], "buyer@ipsol-intl.com")
            return self.assigned
        if dt == "Email Account":
            permitted = kwargs["filters"]["email_id"][1]
            names = kwargs["filters"]["name"][1]
            return [account for account in self.accounts if account.name in names and account.email_id in permitted]
        return []

    def add(self, name="MAIL1", **kwargs):
        doc = Record(name=name, subject="Valve inquiry", sender="customer@example.com", recipients="sales@ipsol-intl.com", cc="engineer@example.com", sent_or_received="Received", communication_medium="Email", reference_doctype="Opportunity", reference_name="OP1", communication_date="2026-12-05 10:00:00", creation="2026-12-05 10:00:00", content="<p>External message</p>", custom_customer_read=0, check_permission=Mock())
        doc.update(kwargs)
        self.mail[name] = doc
        return doc

    def forward(self, **kwargs):
        return self.add(sender="sales@ipsol-intl.com", recipients="crm@ipsol-intl.com", cc="", content="<p>INTERNAL COSTING NOTE</p><div>From: Customer &lt;customer@example.com&gt;</div><div>Sent: 4 December 2026 09:00</div><div>To: sales@ipsol-intl.com</div><div>CC: engineer@example.com</div><div>Subject: RFQ DM.27006</div><p>Please quote these valves.</p>", **kwargs)

    def test_batch_messages_authorizes_every_communication_and_batches_files(self):
        first = self.add()
        second = self.add("MAIL2")
        self.files = [Record(name="FILE1", file_name="Offer.pdf", file_url="/private/files/Offer.pdf", is_private=1, attached_to_name="MAIL1")]
        result = self.service.messages("Opportunity", "OP1", json.dumps(["MAIL1", "MAIL2", "MAIL1"]))
        self.assertEqual([row["name"] for row in result["rows"]], ["MAIL1", "MAIL2"])
        self.assertEqual(result["rows"][0]["files"][0].name, "FILE1")
        self.assertEqual(result["rows"][0]["section"], "customer")
        first.check_permission.assert_called_once_with("read")
        second.check_permission.assert_called_once_with("read")
        self.frappe.get_list.assert_called_once()

    def test_batch_rejects_wrong_deal_before_file_query(self):
        self.add()
        self.add("WRONG", reference_name="OP2")
        with self.assertRaisesRegex(ValueError, "not part"):
            self.service.messages("Opportunity", "OP1", ["MAIL1", "WRONG"])
        self.frappe.get_list.assert_not_called()

    def test_batch_rejects_unreadable_message_without_partial_results(self):
        self.add()
        self.add("PRIVATE", check_permission=Mock(side_effect=PermissionError("private")))
        with self.assertRaises(PermissionError):
            self.service.messages("Opportunity", "OP1", ["MAIL1", "PRIVATE"])
        self.frappe.get_list.assert_not_called()

    def test_batch_limits_and_payload_types_are_enforced(self):
        for value in (["M"] * 21, [], {"name": "M"}, "not-json", [None], [""]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.service.messages("Opportunity", "OP1", value)
        self.frappe.get_doc.assert_not_called()

    def test_read_batch_validates_whole_request_before_mutation(self):
        self.add()
        self.add("WRONG", reference_doctype="Supplier Quotation", reference_name="SQ1")
        with self.assertRaises(ValueError):
            self.service.set_read_many("Opportunity", "OP1", ["MAIL1", "WRONG"])
        self.frappe.db.set_value.assert_not_called()
        self.queue_context.assert_not_called()

    def test_read_batch_rejects_sent_messages_before_mutation(self):
        self.add()
        self.add("SENT", sent_or_received="Sent")
        with self.assertRaisesRegex(ValueError, "Only incoming"):
            self.service.set_read_many("Opportunity", "OP1", ["MAIL1", "SENT"])
        self.frappe.db.set_value.assert_not_called()

    def test_read_batch_deduplicates_and_enqueues_one_recount(self):
        self.add()
        self.add("READ", custom_customer_read=1)
        result = self.service.set_read_many("Opportunity", "OP1", ["MAIL1", "MAIL1", "READ"])
        self.assertEqual(result, {"read": True, "updated": 1, "communications": ["MAIL1"]})
        self.frappe.db.set_value.assert_called_once_with("Communication", "MAIL1", "custom_customer_read", 1, update_modified=False)
        self.queue_context.assert_called_once_with("Opportunity", "OP1", None)
        self.doc.check_permission.assert_called_once_with("write")

    def test_read_batch_bounds_and_no_write_permission(self):
        with self.assertRaises(ValueError):
            self.service.set_read_many("Opportunity", "OP1", ["M"] * 101)
        self.doc.check_permission.side_effect = PermissionError()
        with self.assertRaises(PermissionError):
            self.service.set_read_many("Opportunity", "OP1", ["M"])
        self.frappe.db.set_value.assert_not_called()

    def test_headers_sections_keep_counts_and_pagination(self):
        customer = self.add()
        internal = self.add("INTERNAL", sender="team@ipsol-intl.com", recipients="crm@ipsol-intl.com", cc="")
        other = self.add("OTHER", sender="", recipients="", cc="", sent_or_received="")
        with patch.object(self.service, "_all_headers", return_value=[customer, internal, other]):
            result = self.service.headers("Opportunity", "OP1", section="internal", page_length=1)
        self.assertEqual([row.name for row in result["rows"]], ["INTERNAL"])
        self.assertEqual(result["sections"], {"customer": 1, "internal": 1, "other": 1})
        self.assertEqual(result["counts"]["unread"], 1)
        self.assertEqual(result["customer_rfq"], "DM.27006")
        self.assertEqual(result["opportunity"], "OP1")

    def test_forwarded_inquiry_uses_real_id_and_omits_internal_introduction(self):
        self.forward()
        result = self.service.message("Opportunity", "OP1", "MAIL1")
        inquiry = result["extracted_customer"]
        self.assertEqual(inquiry["source_communication"], "MAIL1")
        self.assertIn("Please quote", inquiry["content"])
        self.assertNotIn("INTERNAL COSTING", inquiry["content"])
        self.assertIn("INTERNAL COSTING", result["content"])
        self.assertEqual(inquiry["display_format"], "stored-email-html")
        self.assertIn("Please quote", inquiry["display_html"])
        self.assertNotIn("INTERNAL COSTING", inquiry["display_html"])
        self.assertIn("INTERNAL COSTING", result["display_html"])

    def test_display_markup_is_separate_from_safe_message_content(self):
        raw = '<html><head><style>.brand{color:red}</style></head><body><p class="brand"><img src="/private/files/logo.png?fid=FILE">Offer</p></body></html>'
        self.add(content=raw)
        with patch.object(self.service, "sanitize_html", return_value="<p>Sanitized offer</p>"):
            result = self.service.message("Opportunity", "OP1", "MAIL1")
        self.assertEqual(result["display_html"], raw)
        self.assertEqual(result["display_format"], "stored-email-html")
        self.assertEqual(result["content"], "<p>Sanitized offer</p>")

    def test_batch_display_retains_both_sent_and_received_formatting(self):
        received = self.add(content='<div class="received" style="background:#123">Customer</div>')
        sent = self.add("SENT", sent_or_received="Sent", sender="sales@ipsol-intl.com", recipients="customer@example.com", content='<table bgcolor="#fed"><tr><td>Offer</td></tr></table>')
        result = self.service.messages("Opportunity", "OP1", [received.name, sent.name])
        self.assertEqual([row["display_html"] for row in result["rows"]], [received.content, sent.content])

    def test_display_source_is_not_prepared_for_unauthorized_message(self):
        self.add(reference_name="OTHER_OPPORTUNITY", content='<style>.secret{color:red}</style><p>Other deal</p>')
        with patch.object(self.service, "stored_email_html") as renderer, self.assertRaisesRegex(ValueError, "not part"):
            self.service.message("Opportunity", "OP1", "MAIL1")
        renderer.assert_not_called()

    def test_composer_and_history_do_not_use_display_source(self):
        mail = self.add(content='<style>.private{color:red}</style><p class="private">Original formatted body</p>')
        with patch.object(self.service, "sanitize_html", return_value="<p>Safe quotation content</p>"), patch.object(self.service, "_all_headers", return_value=[mail]), patch.object(self.service, "stored_email_html") as display:
            compose = self.service.compose_context("Opportunity", "OP1", communication=mail.name, mode="reply")
            history = self.service.history("Opportunity", "OP1")
        display.assert_not_called()
        self.assertNotIn("display_html", compose)
        self.assertIn("Safe quotation content", compose["selected_html"])
        self.assertNotIn("Original formatted body", compose["selected_html"])
        self.assertIn("Safe quotation content", history["html"])
        self.assertNotIn("Original formatted body", history["html"])

    def test_reply_to_crm_forward_targets_customer_and_keeps_source(self):
        self.forward()
        result = self.service.compose_context("Opportunity", "OP1", communication="MAIL1", mode="all")
        self.assertEqual(result["recipients"], "customer@example.com")
        self.assertEqual(result["cc"], "engineer@example.com")
        self.assertEqual(result["communication"], "MAIL1")
        self.assertEqual(result["last_email"]["name"], "MAIL1")
        self.assertNotIn("INTERNAL COSTING", result["selected_html"])
        self.assertEqual(result["senders"], ["sales@ipsol-intl.com"])
        self.assertEqual(result["signatures"], {"sales@ipsol-intl.com": "<p>Sales Team</p>"})

    def test_reply_to_internal_message_requires_customer_email(self):
        self.add(sender="team@ipsol-intl.com", recipients="crm@ipsol-intl.com", cc="", content="Internal budget discussion")
        with self.assertRaisesRegex(ValueError, "Select a customer"):
            self.service.compose_context("Opportunity", "OP1", communication="MAIL1", mode="reply")

    def test_unassigned_or_other_company_accounts_cannot_expose_signatures(self):
        self.add()
        self.assigned = [Record(email_account="NIKEON Sales", email_id="sales@ngt-fzco.ae")]
        with self.assertRaisesRegex(ValueError, "Configure an outgoing"):
            self.service.compose_context("Opportunity", "OP1", mode="new")
        self.assigned = []
        with self.assertRaisesRegex(ValueError, "Assign an outgoing"):
            self.service.compose_context("Opportunity", "OP1", mode="new")

    def test_shared_sender_address_cannot_expose_unassigned_account_signature(self):
        self.assigned = [Record(email_account="IPSOL Sales", email_id="sales@ipsol-intl.com")]
        self.accounts.append(Record(name="Private Sales Account", email_id="sales@ipsol-intl.com", ipsol_company="IPSOL", signature="PRIVATE UNASSIGNED SIGNATURE"))
        result = self.service.compose_context("Opportunity", "OP1", mode="new")
        self.assertEqual(result["senders"], ["sales@ipsol-intl.com"])
        self.assertEqual(result["signatures"], {"sales@ipsol-intl.com": "<p>Sales Team</p>"})
        account_query = next(call for call in self.frappe.get_all.call_args_list if call.args[0] == "Email Account")
        self.assertEqual(account_query.kwargs["filters"]["name"], ["in", ["IPSOL Sales"]])

    def test_sender_assignment_requires_account_identity(self):
        self.assigned = [Record(email_id="sales@ipsol-intl.com")]
        with self.assertRaisesRegex(ValueError, "Assign an outgoing"):
            self.service.compose_context("Opportunity", "OP1", mode="new")
        self.assertNotIn("Email Account", [call.args[0] for call in self.frappe.get_all.call_args_list])

    def test_new_customer_compose_never_targets_internal_contact(self):
        self.ctx["addresses"] = {"crm@ipsol-intl.com"}
        forward = self.forward()
        with patch.object(self.service, "_all_headers", return_value=[forward]):
            result = self.service.compose_context("Opportunity", "OP1", mode="new")
        self.assertEqual(result["recipients"], "customer@example.com")
        self.assertEqual(result["selected_html"], "")

    def test_new_compose_prefers_actual_latest_customer_over_stale_contact(self):
        self.ctx["addresses"] = {"old-contact@example.com"}
        latest = self.add("LATEST", sender="new-buyer@example.com")
        previous = self.add("PREVIOUS", sender="old-contact@example.com")
        internal = self.add("INTERNAL", sender="staff@ipsol-intl.com", recipients="crm@ipsol-intl.com", cc="")
        with patch.object(self.service, "_all_headers", return_value=[internal, latest, previous]):
            result = self.service.compose_context("Opportunity", "OP1", mode="new")
        self.assertEqual(result["recipients"], "new-buyer@example.com")
        self.assertEqual(result["recipient_source"], "LATEST")
        self.assertIsNone(result["communication"])
        self.assertNotIn("last_email", result)

    def test_new_compose_prefers_forwarded_customer_over_stale_contact(self):
        self.ctx["addresses"] = {"old-contact@example.com"}
        forward = self.forward()
        with patch.object(self.service, "_all_headers", return_value=[forward]):
            result = self.service.compose_context("Opportunity", "OP1", mode="new")
        self.assertEqual(result["recipients"], "customer@example.com")
        self.assertEqual(result["recipient_source"], "MAIL1")

    def test_new_compose_without_customer_history_keeps_known_external_contact(self):
        with patch.object(self.service, "_all_headers", return_value=[]):
            result = self.service.compose_context("Opportunity", "OP1", mode="new")
        self.assertEqual(result["recipients"], "customer@example.com")

    def test_history_newest_first_excludes_internal_notes_and_deduplicates_intake(self):
        newest = self.add("NEW", content="Newest customer reply")
        internal = self.add("NOTE", sender="team@ipsol-intl.com", recipients="crm@ipsol-intl.com", cc="", content="SECRET INTERNAL PRICE")
        inquiry = self.forward(name="FORWARD1")
        duplicate = self.forward(name="FORWARD2")
        older = self.add("OLD", content="Older customer reply")
        self.files = [Record(name="INTERNAL_FILE", attached_to_name="NOTE"), Record(name="FORWARD_FILE", attached_to_name="FORWARD1"), Record(name="CUSTOMER_FILE", attached_to_name="NEW")]
        with patch.object(self.service, "_all_headers", return_value=[newest, internal, inquiry, duplicate, older]):
            result = self.service.history("Opportunity", "OP1")
        self.assertEqual(result["count"], 3)
        self.assertLess(result["html"].index("Newest customer reply"), result["html"].index("Older customer reply"))
        self.assertNotIn("SECRET INTERNAL PRICE", result["html"])
        self.assertNotIn("INTERNAL COSTING", result["html"])
        self.assertEqual([file.name for file in result["files"]], ["CUSTOMER_FILE"])

    def test_history_rejects_over_200_before_loading_bodies(self):
        with patch.object(self.service, "_all_headers", return_value=[Record(name="M")] * 201), self.assertRaisesRegex(ValueError, "more than 200"):
            self.service.history("Opportunity", "OP1")
        self.frappe.get_doc.assert_not_called()

    def test_subject_preserves_reference_without_repeated_re_prefixes(self):
        self.add(subject="Re: Re: Technical clarification")
        result = self.service.compose_context("Opportunity", "OP1", communication="MAIL1", mode="reply")
        self.assertEqual(result["subject"], "Re: Technical clarification [RFQ # DM.27006]")


class ConversationPresentationPolicyTests(unittest.TestCase):
    def test_internal_only_and_external_customer_classification(self):
        self.assertEqual(conversation_section({"sender": "team@ipsol-intl.com", "recipients": "crm@ipsol-intl.com", "sent_or_received": "Received"})[0], "internal")
        self.assertEqual(conversation_section({"sender": "customer@example.com", "recipients": "crm@ipsol-intl.com", "sent_or_received": "Received"})[0], "customer")
        self.assertEqual(conversation_section({"sender": "team@ngt-fzco.ae", "recipients": "customer@example.com", "sent_or_received": "Sent"})[0], "customer")

    def test_reply_all_removes_both_companies_internal_addresses(self):
        message = {"sender": "customer@example.com", "recipients": "crm@ipsol-intl.com", "cc": "colleague@ngt-fzco.ae, engineer@example.com", "sent_or_received": "Received"}
        self.assertEqual(reply_recipients(message, ["sales@ipsol-intl.com"], True), ("customer@example.com", "engineer@example.com"))

    def test_sent_message_reply_keeps_to_and_cc_separate(self):
        message = {"sender": "sales@ipsol-intl.com", "recipients": "customer@example.com", "cc": "engineer@example.com", "sent_or_received": "Sent"}
        self.assertEqual(reply_recipients(message, ["sales@ipsol-intl.com"], True), ("customer@example.com", "engineer@example.com"))

    def test_forward_extraction_requires_real_external_header_bundle(self):
        base = {"name": "MAIL", "sender": "staff@ipsol-intl.com", "recipients": "crm@ipsol-intl.com", "sent_or_received": "Received"}
        self.assertIsNone(forwarded_customer({**base, "content": "From: billing@example.com\nPlease pay"}))
        self.assertIsNone(forwarded_customer({**base, "content": "From: staff@ngt-fzco.ae\nDate: today\nSubject: Budget\nInternal budget"}))
        result = forwarded_customer({**base, "content": "Our internal notes\nFrom: Buyer <buyer@example.com>\nDate: 2026-12-04\nSubject: RFQ\nPrice < 100 please"})
        self.assertEqual(result["source_communication"], "MAIL")
        self.assertEqual(result["sender"], "buyer@example.com")
        self.assertEqual(result["sender_full_name"], "Buyer")
        self.assertNotIn("internal notes", result["content"])
        self.assertIn("&lt; 100", result["content"])


class UnmatchedRFQTests(unittest.TestCase):
    add = ConversationReviewAPITests.add
    get_all = ConversationReviewAPITests.get_all

    def setUp(self):
        ConversationReviewAPITests.setUp(self)
        self.rfq = Record(doctype="Request for Quotation", name="RFQ1", company="IPSOL", check_permission=Mock(), suppliers=[Record(supplier="A", email_id="a@vendor.example"), Record(supplier="B", email_id="b@vendor.example"), Record(supplier="C", email_id="c@vendor.example")])
        self.visible = {"A", "C"}
        self.frappe.get_doc.side_effect = lambda dt, name: self.rfq if dt == "Request for Quotation" and name == "RFQ1" else self.mail[name]
        self.frappe.db.get_value = Mock(side_effect=lambda dt, name, field: "NIKEON" if name == "Other Company Inbox" else None)

    def get_list(self, dt, **kwargs):
        if dt == "Supplier":
            return [Record(name=name) for name in self.visible]
        if dt == "Communication":
            self.assertEqual(kwargs["filters"], {"reference_doctype": "Request for Quotation", "reference_name": "RFQ1", "communication_medium": "Email"})
            return [Record(row) for row in self.mail.values() if row.reference_doctype == "Request for Quotation" and row.reference_name == "RFQ1" and row.communication_medium == "Email" and row.name != "DENIED"]
        return ConversationReviewAPITests.get_list(self, dt, **kwargs)

    def rfq_mail(self, name="UNMATCHED", **kwargs):
        return self.add(name, reference_doctype="Request for Quotation", reference_name="RFQ1", sender="unknown@vendor.example", **kwargs)

    def test_only_readable_unassigned_direct_rfq_mail_is_returned(self):
        self.rfq_mail()
        self.rfq_mail("ASSIGNED", custom_rfq_supplier="A")
        exact = self.rfq_mail("EXACT")
        exact["sender"] = "a@vendor.example"
        self.rfq_mail("HIDDEN", custom_rfq_supplier="B")
        self.rfq_mail("OTHER_COMPANY", ipsol_company="NIKEON")
        self.rfq_mail("DENIED")
        self.add("OTHER_RFQ", reference_doctype="Request for Quotation", reference_name="RFQ2")
        result = self.service.unmatched_headers("RFQ1")
        self.assertEqual([row.name for row in result["rows"]], ["UNMATCHED"])
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["rows"][0]["section"], "unmatched")
        self.rfq.check_permission.assert_called_once_with("read")

    def test_hidden_supplier_participants_and_reply_chains_are_suppressed(self):
        hidden = self.rfq_mail("HIDDEN", custom_rfq_supplier="B", message_id="<hidden@id>")
        hidden["sender"] = "b@vendor.example"
        self.rfq_mail("ALTERNATE", in_reply_to="hidden@id", message_id="alternate@id")
        self.rfq_mail("DESCENDANT", in_reply_to="ALTERNATE")
        self.rfq_mail("HIDDEN_CC", cc="b@vendor.example")
        self.assertEqual(self.service.unmatched_headers("RFQ1")["total"], 0)

    def test_ambiguous_match_requires_every_matching_supplier_visible(self):
        self.rfq.suppliers[0]["email_id"] = "shared@vendor.example"
        self.rfq.suppliers[2]["email_id"] = "shared@vendor.example"
        row = self.rfq_mail()
        row["sender"] = "shared@vendor.example"
        self.assertEqual(self.service.unmatched_headers("RFQ1")["total"], 1)
        self.visible = {"A"}
        self.assertEqual(self.service.unmatched_headers("RFQ1")["total"], 0)

    def test_no_visible_suppliers_does_not_query_communications(self):
        self.visible = set()
        self.rfq_mail()
        self.assertEqual(self.service.unmatched_headers("RFQ1")["total"], 0)
        self.assertEqual([query.args[0] for query in self.frappe.get_list.call_args_list], ["Supplier"])

    def test_queued_messages_and_scoped_manual_decisions_stay_out(self):
        self.rfq.suppliers[0]["ipsol_communication"] = "QUEUED"
        self.rfq_mail("QUEUED")
        self.rfq_mail("MANUAL")
        self.rfq_mail("EXCLUDED")
        self.frappe.db.exists.return_value = True
        links = [Record(scope_key=self.service.scope_key("Request for Quotation", "RFQ1", "A"), communication="MANUAL"), Record(scope_key=self.service.scope_key("Request for Quotation", "RFQ1", "B"), communication="EXCLUDED")]
        self.frappe.get_all.side_effect = lambda dt, **kwargs: links if dt == "IPSOL Conversation Link" else []
        self.assertEqual(self.service.unmatched_headers("RFQ1")["total"], 0)
        self.assertEqual(self.frappe.get_all.call_args.args[0], "IPSOL Conversation Link")

    def test_other_company_mailbox_is_suppressed_even_if_native_reference_matches(self):
        self.rfq_mail(email_account="Other Company Inbox")
        self.assertEqual(self.service.unmatched_headers("RFQ1")["total"], 0)

    def test_hidden_queued_root_blocks_message_id_reply_chain(self):
        self.rfq.suppliers[1]["ipsol_communication"] = "QUEUED_HIDDEN"
        self.rfq_mail("QUEUED_HIDDEN", message_id="<hidden-queued@id>")
        self.rfq_mail("UNKNOWN_REPLY", in_reply_to="hidden-queued@id")
        self.assertEqual(self.service.unmatched_headers("RFQ1")["total"], 0)

    def test_unmatched_batch_validates_ids_and_returns_rich_content(self):
        mail = self.rfq_mail()
        self.files = [Record(name="OFFER", file_name="Offer.pdf", file_url="/private/files/Offer.pdf", attached_to_name="UNMATCHED")]
        result = self.service.unmatched_messages("RFQ1", ["UNMATCHED"])
        self.assertEqual(result["rows"][0]["name"], "UNMATCHED")
        self.assertEqual(result["rows"][0]["section"], "unmatched")
        self.assertEqual(result["rows"][0]["display_html"], mail.content)
        self.assertEqual(result["rows"][0]["display_format"], "stored-email-html")
        self.assertEqual(result["rows"][0]["files"][0].name, "OFFER")
        mail.check_permission.assert_called_once_with("read")
        self.frappe.db.set_value.assert_not_called()

    def test_unmatched_batch_cannot_fetch_assigned_or_inaccessible_mail(self):
        self.rfq_mail("ASSIGNED", custom_rfq_supplier="B")
        with self.assertRaisesRegex(ValueError, "no longer"):
            self.service.unmatched_messages("RFQ1", ["ASSIGNED"])
        self.assertNotIn("File", [query.args[0] for query in self.frappe.get_list.call_args_list])
        with self.assertRaises(ValueError):
            self.service.unmatched_messages("RFQ1", ["X"] * 21)

    def test_unmatched_batch_rechecks_assignment_before_returning_content(self):
        mail = self.rfq_mail()
        original_get_doc = self.frappe.get_doc.side_effect

        def changed(dt, name):
            if dt == "Communication":
                mail["custom_rfq_supplier"] = "B"
            return original_get_doc(dt, name)

        self.frappe.get_doc.side_effect = changed
        with self.assertRaisesRegex(ValueError, "assignment changed"):
            self.service.unmatched_messages("RFQ1", ["UNMATCHED"])
        self.assertNotIn("File", [query.args[0] for query in self.frappe.get_list.call_args_list])


if __name__ == "__main__":
    unittest.main()
