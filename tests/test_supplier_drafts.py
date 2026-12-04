"""Regression tests for generated drafts and permission-scoped attachments."""
import html
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


class Doc(types.SimpleNamespace):
    def get(self, key, default=None):
        return getattr(self, key, default)


class SupplierDraftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        frappe = types.ModuleType("frappe")
        frappe.whitelist = lambda *a, **k: lambda function: function
        frappe.throw = lambda message: (_ for _ in ()).throw(ValueError(message))
        utils = types.ModuleType("frappe.utils")
        utils.flt = lambda value: float(value or 0)
        utils.validate_email_address = lambda email, **kwargs: email
        utils.escape_html = html.escape
        frappe.utils = utils
        frappe.db = Doc(get_value=Mock(), set_value=Mock(), exists=Mock(return_value=False))
        frappe.get_doc = Mock()
        frappe.get_all = Mock()
        frappe.get_list = Mock()
        frappe.copy_doc = Mock()
        path = Path(__file__).parents[1] / "ipsol_rfq_manager/supplier_development.py"
        spec = importlib.util.spec_from_file_location("_supplier_development_under_test", path)
        service = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"frappe": frappe, "frappe.utils": utils}):
            spec.loader.exec_module(service)
        cls.service, cls.frappe = service, frappe

    def setUp(self):
        self.frappe.get_doc.reset_mock(return_value=True, side_effect=True)
        self.frappe.get_all.reset_mock(return_value=True, side_effect=True)
        self.frappe.get_list.reset_mock(return_value=True, side_effect=True)
        self.frappe.copy_doc.reset_mock(return_value=True, side_effect=True)
        self.frappe.db.exists.return_value = False
        self.frappe.db.get_value.reset_mock()
        self.frappe.db.set_value.reset_mock()
        self.row = Doc(doctype="Request for Quotation Supplier", name="ROW1", supplier="Vendor")
        self.rfq = Doc(doctype="Request for Quotation", name="RFQ1", company="IPSOL", docstatus=1, suppliers=[self.row], check_permission=Mock(), add_comment=Mock())
        self.quote = Doc(doctype="Supplier Quotation", name="SQ1", company="IPSOL", supplier="Vendor", docstatus=0, items=[Doc(rate=123, price_list_rate=123, request_for_quotation="RFQ1")], flags={}, check_permission=Mock(), insert=Mock(), calculate_taxes_and_totals=Mock(), add_comment=Mock())

    def test_repeated_quotation_received_reuses_existing_draft(self):
        created = []
        self.quote.flags = Doc()
        mapper = Mock(return_value=self.quote)
        erp_module = types.ModuleType("erpnext.buying.doctype.request_for_quotation.request_for_quotation")
        erp_module.make_supplier_quotation_from_rfq = mapper
        self.quote.insert.side_effect = lambda: created.append("SQ1")
        self.frappe.get_all.side_effect = lambda dt, **kwargs: (["SQ1"] if created else [])
        self.frappe.get_doc.side_effect = lambda dt, name: self.rfq if dt == "Request for Quotation" else self.quote
        with patch.dict(sys.modules, {erp_module.__name__: erp_module}), patch.object(self.service, "sync_offer_attachments", return_value={"attached": 2}):
            first = self.service.set_response("RFQ1", "Vendor", "Quotation Received")
            second = self.service.set_response("RFQ1", "Vendor", "Quotation Received")
        self.assertEqual(first["supplier_quotation"], second["supplier_quotation"])
        self.quote.insert.assert_called_once()
        mapper.assert_called_once_with("RFQ1", for_supplier="Vendor")
        # Lock exists on the exact supplier child before querying/creating.
        self.assertEqual(self.frappe.db.get_value.call_args_list[0].kwargs, {"for_update": True})

    def test_generated_draft_clears_native_price_defaults_once(self):
        self.quote.flags = {"ipsol_zero_draft_rates": True}
        self.service.zero_draft_rates(self.quote)
        self.assertEqual(self.quote.items[0].rate, 0)
        self.quote.calculate_taxes_and_totals.assert_called_once()
        # Subsequent request reloaded from DB has no transient creation flag.
        self.quote.flags = {}
        self.quote.items[0].rate = 250
        self.quote.ipsol_price_entry_required = 1
        self.quote.ipsol_prices_reviewed = 0
        self.service.zero_draft_rates(self.quote)
        self.assertEqual(self.quote.items[0].rate, 250)

    def test_review_gate_never_zeros_or_discards_staff_prices(self):
        self.quote.ipsol_price_entry_required = 1
        self.quote.ipsol_prices_reviewed = 0
        with self.assertRaisesRegex(ValueError, "Prices Reviewed"):
            self.service.validate_price_entry(self.quote)
        self.assertEqual(self.quote.items[0].rate, 123)
        self.quote.ipsol_prices_reviewed = 1
        self.service.validate_price_entry(self.quote)
        self.quote.items[0].rate = 0
        with self.assertRaisesRegex(ValueError, "positive price"):
            self.service.validate_price_entry(self.quote)

    def test_attachment_preserves_private_file_and_is_idempotent(self):
        source = Doc(name="FILE1", file_name="offer.pdf", file_url="/private/files/offer.pdf", is_private=1, check_permission=Mock())
        copies = []
        def make_copy(doc):
            copied = Doc(file_name=doc.file_name, file_url=doc.file_url, is_private=doc.is_private)
            copied.insert = Mock(side_effect=lambda: copies.append(copied))
            return copied
        self.frappe.get_doc.side_effect = lambda dt, name: source if dt == "File" else (self.quote if dt == "Supplier Quotation" else Doc(check_permission=Mock()))
        self.frappe.get_list.return_value = ["FILE1"]
        self.frappe.copy_doc.side_effect = make_copy
        self.frappe.db.exists.side_effect = lambda *args, **kwargs: bool(copies)
        conversations = types.ModuleType("ipsol_rfq_manager.unified_conversations")
        conversations.context = Mock(return_value={})
        conversations._get_message = Mock()
        with patch.dict(sys.modules, {conversations.__name__: conversations}), patch.object(self.service, "context", return_value=(self.rfq, self.row)), patch.object(self.service, "quotation_links", return_value=[Doc(name="SQ1")]):
            self.assertEqual(self.service.attach_offer_email("RFQ1", "Vendor", "SQ1", "MAIL1"), {"attached": 1})
            self.assertEqual(self.service.attach_offer_email("RFQ1", "Vendor", "SQ1", "MAIL1"), {"attached": 0})
        self.assertEqual(len(copies), 1)
        self.assertEqual(copies[0].is_private, 1)
        self.assertEqual(copies[0].attached_to_doctype, "Supplier Quotation")
        self.assertEqual(copies[0].attached_to_name, "SQ1")
        source.check_permission.assert_called_with("read")
        self.frappe.db.exists.side_effect = None

    def test_attachment_cannot_cross_companies(self):
        self.quote.company = "NIKEON"
        self.frappe.get_doc.return_value = self.quote
        with patch.object(self.service, "context", return_value=(self.rfq, self.row)), patch.object(self.service, "quotation_links", return_value=[Doc(name="SQ1")]):
            with self.assertRaisesRegex(ValueError, "same company"):
                self.service.attach_offer_email("RFQ1", "Vendor", "SQ1", "MAIL1")
        self.frappe.get_list.assert_not_called()
        self.frappe.copy_doc.assert_not_called()

    def test_customer_email_is_rejected_before_any_file_is_copied(self):
        self.frappe.get_doc.return_value = self.quote
        conversations = types.ModuleType("ipsol_rfq_manager.unified_conversations")
        conversations.context = Mock(return_value={})
        conversations._get_message = Mock(side_effect=ValueError("Email is not part of this conversation."))
        with patch.dict(sys.modules, {conversations.__name__: conversations}), patch.object(self.service, "context", return_value=(self.rfq, self.row)), patch.object(self.service, "quotation_links", return_value=[Doc(name="SQ1")]):
            with self.assertRaisesRegex(ValueError, "not part"):
                self.service.attach_offer_email("RFQ1", "Vendor", "SQ1", "CUSTOMER-MAIL")
        self.frappe.get_list.assert_not_called()
        self.frappe.copy_doc.assert_not_called()


if __name__ == "__main__":
    unittest.main()
