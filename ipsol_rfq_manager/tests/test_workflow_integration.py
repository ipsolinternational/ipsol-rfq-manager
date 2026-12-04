"""Real ERPNext v16 workflow tests for a migrated, disposable Bench test site.

Run after `bench --site <test-site> migrate` with:
  bench --site <test-site> run-tests --app ipsol_rfq_manager \
      --module ipsol_rfq_manager.tests.test_workflow_integration

This suite was added for deployment validation. It is separate from the offline
tests and must not be described as executed unless it ran on an ERPNext site.
ERPNext test fixtures are used; RFQ dispatch, background work and all outbound
email calls are disabled/asserted. Never run on a production database.
"""
import json
from unittest.mock import patch

import frappe
from frappe.utils import add_days, today

from erpnext.crm.doctype.opportunity.opportunity import make_request_for_quotation
from erpnext.crm.doctype.opportunity.test_opportunity import make_opportunity
from erpnext.tests.utils import ERPNextTestSuite

from ipsol_rfq_manager.control_center import submit_quotation
from ipsol_rfq_manager.opportunity_procurement import compare_items, create_customer_quotation
from ipsol_rfq_manager.order_integration import prepare_purchase_order, prepare_sales_order
from ipsol_rfq_manager.supplier_development import set_response, sync_offer_attachments


class TestProcurementWorkflow(ERPNextTestSuite):
    def setUp(self):
        super().setUp()
        self.original_user = frappe.session.user
        frappe.set_user("Administrator")
        self.load_test_records("Quotation")
        self.load_test_records("Request for Quotation")
        self.assertTrue(frappe.db.exists("DocType", "IPSOL Confidential Costing"),
                        "Migrate the app before running workflow integration tests.")
        self.assertTrue(frappe.get_meta("Supplier Quotation").has_field("ipsol_prices_reviewed"))
        self.assertTrue(frappe.conf.get("encryption_key"), "The test site needs its own encryption_key.")
        self.currency = frappe.get_cached_value("Company", "_Test Company", "default_currency")
        frappe.db.set_value("Company", "_Test Company", "ipsol_minimum_margin", 0, update_modified=False)
        self.config = patch.dict(frappe.conf, {"ipsol_rfq_dispatch_enabled": 0,
            "ipsol_v13_customer_counters": 0, "ipsol_daily_procurement_summary": 0,
            "ipsol_free_automation": 0, "ipsol_v13_order_guard": 1})
        self.config.start()
        self.addCleanup(self.config.stop)
        self.mail = patch("frappe.sendmail", side_effect=AssertionError("Integration tests must not send email"))
        self.mail.start()
        self.addCleanup(self.mail.stop)
        self.enqueue = patch("frappe.enqueue", return_value=None)
        self.enqueue.start()
        self.addCleanup(self.enqueue.stop)

    def tearDown(self):
        frappe.set_user(self.original_user)
        super().tearDown()

    def make_inquiry_and_rfq(self, supplier="_Test Supplier", qty=10):
        opportunity = make_opportunity(with_items=1, qty=qty, currency=self.currency)
        rfq = make_request_for_quotation(opportunity.name)
        rfq.company = opportunity.company
        rfq.message_for_supplier = "Integration test RFQ. Do not email."
        rfq.set("suppliers", [{"supplier": supplier, "supplier_name": supplier, "send_email": 0}])
        for row in rfq.items:
            row.schedule_date = add_days(today(), 14)
            row.ipsol_opportunity_item = opportunity.items[0].name
        rfq.insert()
        rfq.submit()
        self.assertFalse(any(row.get("ipsol_dispatch_state") for row in rfq.suppliers))
        return opportunity, rfq

    def priced_supplier_offer(self, rfq, supplier="_Test Supplier", rate=100):
        result = set_response(rfq.name, supplier, "Quotation Received")
        quote = frappe.get_doc("Supplier Quotation", result["supplier_quotation"])
        self.assertEqual(quote.docstatus, 0)
        self.assertTrue(all(float(row.rate) == 0 for row in quote.items), "Price lists must not prefill the supplier's offered prices.")
        quote.currency = self.currency
        quote.conversion_rate = 1
        quote.valid_till = add_days(today(), 30)
        quote.ipsol_technical_compliance = "Compliant"
        quote.ipsol_prices_reviewed = 1
        for row in quote.items:
            row.rate = row.price_list_rate = rate
            row.ipsol_technical_compliance = "Compliant"
        quote.save()
        quote.submit()
        return quote

    def costed_customer_offer(self, opportunity, supplier_quote):
        rows = compare_items(opportunity.name, self.currency)
        selected = next(row for row in rows if row["quotation"] == supplier_quote.name)
        self.assertEqual(selected["opportunity_item"], opportunity.items[0].name)
        self.assertTrue(selected["selectable"])
        result = create_customer_quotation(opportunity.name, json.dumps([selected["item_row"]]),
            markup=20, currency=self.currency, request_key="test-" + opportunity.name)
        quote = frappe.get_doc("Quotation", result["name"])
        self.assertAlmostEqual(quote.items[0].rate, 120, places=4)
        self.assertEqual(quote.opportunity, opportunity.name)
        self.assertTrue(quote.ipsol_costing)
        # HTTP retry idempotence: same request must not create another quotation.
        repeated = create_customer_quotation(opportunity.name, json.dumps([selected["item_row"]]),
            markup=20, currency=self.currency, request_key="test-" + opportunity.name)
        self.assertEqual(repeated["name"], quote.name)
        return quote

    def test_opportunity_to_supplier_quote_costed_offer_and_partial_orders(self):
        opportunity, rfq = self.make_inquiry_and_rfq()
        supplier_quote = self.priced_supplier_offer(rfq)
        quote = self.costed_customer_offer(opportunity, supplier_quote)
        result = submit_quotation(opportunity.name, quote.name, action="Submit")
        self.assertEqual(result["docstatus"], 1)
        quote.reload()

        # First partial order reserves only four units of the ten-unit offer.
        data = prepare_sales_order(quote.name, json.dumps({quote.items[0].name: 4}))
        sale = frappe.get_doc(data)
        sale.delivery_date = add_days(today(), 14)
        for row in sale.items:
            row.delivery_date = sale.delivery_date
        sale.insert()
        self.assertEqual(sale.items[0].quotation_item, quote.items[0].name)
        self.assertEqual(sale.ipsol_costing, quote.ipsol_costing)
        sale.submit()

        second_data = prepare_sales_order(quote.name)
        second = frappe.get_doc(second_data)
        self.assertAlmostEqual(second.items[0].qty, 6)

        purchase_data = prepare_purchase_order(quote.ipsol_costing, supplier_quote.name, sale.name,
                                              json.dumps({sale.items[0].name: 2}))
        purchase = frappe.get_doc(purchase_data)
        purchase.schedule_date = add_days(today(), 14)
        for row in purchase.items:
            row.schedule_date = purchase.schedule_date
        purchase.insert()
        self.assertEqual(purchase.items[0].sales_order_item, sale.items[0].name)
        self.assertEqual(purchase.items[0].supplier_quotation_item, supplier_quote.items[0].name)
        self.assertAlmostEqual(purchase.items[0].qty, 2)
        self.assertAlmostEqual(purchase.items[0].rate, 100)
        remainder = prepare_purchase_order(quote.ipsol_costing, supplier_quote.name, sale.name)
        self.assertAlmostEqual(remainder["items"][0]["qty"], 2)

        # Editing a saved draft to exceed the SO quantity must fail on save.
        purchase.items[0].qty = 5
        with self.assertRaises(frappe.ValidationError):
            purchase.save()

    def test_quotation_received_is_idempotent_and_copies_private_offer_files(self):
        _opportunity, rfq = self.make_inquiry_and_rfq()
        message = frappe.get_doc(dict(doctype="Communication", communication_type="Communication",
            communication_medium="Email", sent_or_received="Received", subject="Supplier offer " + rfq.name,
            sender="supplier@example.test", recipients="proc@ipsol-intl.com", content="Attached test offer.",
            reference_doctype="Request for Quotation", reference_name=rfq.name,
            custom_rfq_supplier="_Test Supplier", ipsol_company=rfq.company)).insert()
        attachment = frappe.get_doc(dict(doctype="File", file_name="ipsol-integration-offer.txt",
            content="Supplier quotation integration test evidence", is_private=1,
            attached_to_doctype="Communication", attached_to_name=message.name)).insert()
        first = set_response(rfq.name, "_Test Supplier", "Quotation Received")
        second = set_response(rfq.name, "_Test Supplier", "Quotation Received")
        self.assertEqual(first["supplier_quotation"], second["supplier_quotation"])
        files = frappe.get_all("File", filters={"attached_to_doctype": "Supplier Quotation",
            "attached_to_name": first["supplier_quotation"], "file_url": attachment.file_url}, fields=["name", "is_private"])
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].is_private, 1)
        result = sync_offer_attachments(rfq.name, "_Test Supplier", first["supplier_quotation"])
        self.assertEqual(result["attached"], 0)

    def test_unreviewed_draft_cannot_be_submitted(self):
        _opportunity, rfq = self.make_inquiry_and_rfq()
        result = set_response(rfq.name, "_Test Supplier", "Quotation Received")
        quote = frappe.get_doc("Supplier Quotation", result["supplier_quotation"])
        with self.assertRaises(frappe.ValidationError):
            quote.submit()
