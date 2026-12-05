"""Read-only deployment diagnostics against controlled Frappe boundaries."""
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

from ipsol_rfq_manager.conversation_policy import DOCUMENT_TYPES


class Meta:
    def __init__(self, fields):
        self.by_name = {name: types.SimpleNamespace(fieldname=name, fieldtype=kind)
                        for name, kind in fields.items()}

    @property
    def fields(self):
        return list(self.by_name.values())

    def has_field(self, name):
        return name in self.by_name

    def get_field(self, name):
        return self.by_name.get(name)


class ReleaseCheckTests(unittest.TestCase):
    def setUp(self):
        self.metas = {dt: Meta({"naming_series": "Data", "custom_unread_emails": "Int", "custom_emails_today": "Int", "custom_supplier_unread": "Int",
                               **({"ipsol_price_entry_required": "Check", "ipsol_prices_reviewed": "Check", "ipsol_revises": "Data"} if dt == "Supplier Quotation" else {}),
                               "ipsol_conversation_tab": "Tab Break", "ipsol_conversation_section": "Section Break", "ipsol_conversation": "HTML"})
                      for dt in DOCUMENT_TYPES}
        for dt, fields in {
            "IPSOL Confidential Costing": ("company", "snapshot_digest", "costing_snapshot", "approval_status"),
            "IPSOL Sales Activity": ("company", "reference_doctype", "reference_name"),
            "IPSOL Shipment": ("company", "items", "documents"),
            "IPSOL Intercompany Deal": ("selling_company", "buying_company"),
            "IPSOL Supplier Intelligence": ("dashboard",), "IPSOL Management Dashboard": ("dashboard",),
            "IPSOL Supplier Price Intelligence": ("instructions",),
            "Email Account": ("email_id", "enable_outgoing", "ipsol_company"),
            "Client Script": ("dt", "view", "enabled"),
            "Server Script": ("script_type", "reference_doctype", "api_method", "disabled"),
        }.items():
            self.metas[dt] = Meta({name: "Data" for name in fields})
        self.records = {"Client Script": [], "Server Script": [],
                        "Email Account": [{"name": "Sales", "email_id": "sales@example.invalid", "ipsol_company": "Example Company"}]}
        self.frappe = types.ModuleType("frappe")
        self.frappe.whitelist = lambda *args, **kwargs: lambda function: function
        self.frappe.PermissionError = PermissionError
        self.frappe.get_roles = Mock(return_value=["System Manager"])
        self.frappe.conf = {"ipsol_customer_conversation_app": 1, "encryption_key": "SECRET-KEY-MUST-NOT-LEAK",
                            "db_password": "SECRET-PASSWORD-MUST-NOT-LEAK"}
        self.frappe.throw = lambda message, error=ValueError: (_ for _ in ()).throw(error(message))
        self.frappe.get_meta = Mock(side_effect=lambda doctype: self.metas[doctype])
        self.frappe.db = types.SimpleNamespace(
            exists=Mock(side_effect=lambda doctype, name: doctype == "DocType" and name in self.metas),
            set_value=Mock(side_effect=AssertionError("Diagnostics must not mutate records")),
        )
        self.frappe.get_doc = Mock(side_effect=AssertionError("Diagnostics must not create or save documents"))
        self.frappe.enqueue = Mock(side_effect=AssertionError("Diagnostics must not queue jobs"))
        self.frappe.sendmail = Mock(side_effect=AssertionError("Diagnostics must not send email"))

        def get_list(doctype, **kwargs):
            for name in kwargs["fields"]:
                if name != "name" and not self.metas[doctype].has_field(name):
                    raise AssertionError("Diagnostics queried a missing database column: " + name)
            return [{name: row.get(name) for name in kwargs["fields"]} for row in self.records[doctype]]
        self.frappe.get_list = Mock(side_effect=get_list)
        utils = types.ModuleType("frappe.utils")
        utils.cint = lambda value: int(value or 0)
        scheduler = types.ModuleType("frappe.utils.scheduler")
        scheduler.is_scheduler_inactive = Mock(return_value=False)
        self.safe_exec = types.ModuleType("frappe.utils.safe_exec")
        self.safe_exec.is_safe_exec_enabled = Mock(return_value=False)
        modules = {"frappe": self.frappe, "frappe.utils": utils,
                   "frappe.utils.scheduler": scheduler, "frappe.utils.safe_exec": self.safe_exec}
        for path in (
            "erpnext.buying.doctype.request_for_quotation.request_for_quotation.make_supplier_quotation_from_rfq",
            "erpnext.selling.doctype.quotation.quotation.make_sales_order",
            "erpnext.buying.doctype.supplier_quotation.supplier_quotation.make_purchase_order",
            "erpnext.selling.doctype.sales_order.sales_order.make_inter_company_purchase_order",
        ):
            module, name = path.rsplit(".", 1)
            modules[module] = types.ModuleType(module)
            setattr(modules[module], name, Mock())
        self.modules_patch = patch.dict(sys.modules, modules)
        self.modules_patch.start()
        self.addCleanup(self.modules_patch.stop)
        path = Path(__file__).parents[1] / "ipsol_rfq_manager/release_checks.py"
        spec = importlib.util.spec_from_file_location("_release_checks_under_test", path)
        self.service = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.service)

    @staticmethod
    def finding(result, name):
        return next(row for row in result["checks"] if row["check"] == name)

    def test_all_supported_documents_require_a_dedicated_final_section(self):
        result = self.service.check()
        self.assertEqual(len(result["conversation_hosts"]), 11)
        for host in result["conversation_hosts"]:
            with self.subTest(doctype=host["doctype"]):
                self.assertEqual(host["section_type"], "Section Break")
                self.assertTrue(host["types_ready"])
                self.assertTrue(host["layout_ready"])
                self.assertTrue(host["canonical_ready"])
                self.assertIn("Dedicated conversation tab", host["layout_detail"])
        self.assertTrue(self.finding(result, "Conversation field types")["passed"])
        self.assertTrue(self.finding(result, "Conversation tab layout")["passed"])
        self.frappe.db.set_value.assert_not_called()
        self.frappe.get_doc.assert_not_called()
        self.frappe.enqueue.assert_not_called()
        self.frappe.sendmail.assert_not_called()

    def test_old_two_field_panel_reports_missing_section_and_migration(self):
        self.metas["Opportunity"].by_name.pop("ipsol_conversation_section")
        result = self.service.check()
        host = next(row for row in result["conversation_hosts"] if row["doctype"] == "Opportunity")
        self.assertEqual(host["section_type"], "Missing")
        self.assertFalse(host["types_ready"])
        self.assertFalse(host["canonical_ready"])
        self.assertIn("ipsol_conversation_section", self.finding(result, "Opportunity schema")["detail"])
        self.assertFalse(self.finding(result, "Conversation tab layout")["passed"])
        self.assertIn("migration", host["layout_detail"])

    def test_wrong_section_type_cannot_pass_even_with_correct_order(self):
        self.metas["Opportunity"].by_name["ipsol_conversation_section"].fieldtype = "Column Break"
        result = self.service.check()
        host = next(row for row in result["conversation_hosts"] if row["doctype"] == "Opportunity")
        self.assertTrue(host["layout_ready"])
        self.assertFalse(host["types_ready"])
        self.assertFalse(host["canonical_ready"])
        self.assertIn("require the types Tab Break, Section Break and HTML", host["layout_detail"])
        self.assertNotIn("Dedicated conversation tab", host["layout_detail"])
        self.assertFalse(self.finding(result, "Conversation field types")["passed"])

    def test_existing_fields_cannot_mask_wrong_tab_or_column_placement(self):
        ordinary = {"naming_series": "Data", "custom_unread_emails": "Int",
                    "custom_emails_today": "Int", "custom_supplier_unread": "Int"}
        tab = {"ipsol_conversation_tab": "Tab Break"}
        section = {"ipsol_conversation_section": "Section Break"}
        html = {"ipsol_conversation": "HTML"}
        layouts = {
            "leading tab absorbs Details": {**tab, **ordinary, **section, **html},
            "section outside conversation tab": {**ordinary, **section, **tab, **html},
            "column separates section and HTML": {**ordinary, **tab, **section, "custom_column": "Column Break", **html},
            "HTML mounted in the wrong tab": {**ordinary, **tab, **section, "custom_business_tab": "Tab Break", **html},
            "business field follows conversation": {**ordinary, **tab, **section, **html, "custom_price": "Currency"},
        }
        for description, fields in layouts.items():
            with self.subTest(layout=description):
                self.metas["Opportunity"] = Meta(fields)
                result = self.service.check()
                host = next(row for row in result["conversation_hosts"] if row["doctype"] == "Opportunity")
                self.assertTrue(host["types_ready"])
                self.assertFalse(host["layout_ready"])
                self.assertFalse(host["canonical_ready"])
                self.assertTrue(self.finding(result, "Conversation field types")["passed"])
                self.assertFalse(self.finding(result, "Conversation tab layout")["passed"])
                self.assertIn("keep business fields outside this tab", host["layout_detail"])

    def test_unavailable_order_reports_unverified_instead_of_passing(self):
        original = self.metas["Opportunity"]
        for unavailable in (None, [], {}):
            with self.subTest(fields=unavailable):
                self.metas["Opportunity"] = types.SimpleNamespace(
                    fields=unavailable, get_field=original.get_field, has_field=original.has_field)
                result = self.service.check()
                host = next(row for row in result["conversation_hosts"] if row["doctype"] == "Opportunity")
                self.assertTrue(host["types_ready"])
                self.assertFalse(host["canonical_ready"])
                self.assertIn("cannot be verified", host["layout_detail"])
                self.assertIn("migration", host["layout_detail"])
                self.assertFalse(self.finding(result, "Conversation tab layout")["passed"])

    def test_duplicate_canonical_controls_do_not_pass_layout_check(self):
        original = self.metas["Opportunity"]
        self.metas["Opportunity"] = types.SimpleNamespace(
            fields=[original.get_field("ipsol_conversation_tab"), *original.fields],
            get_field=original.get_field, has_field=original.has_field)
        result = self.service.check()
        host = next(row for row in result["conversation_hosts"] if row["doctype"] == "Opportunity")
        self.assertTrue(host["types_ready"])
        self.assertFalse(host["layout_ready"])
        self.assertFalse(host["canonical_ready"])

    def test_disabled_interface_reports_exact_activation_setting(self):
        self.frappe.conf["ipsol_customer_conversation_app"] = 0
        result = self.service.check()
        check = self.finding(result, "Conversation interface activation")
        self.assertFalse(check["passed"])
        self.assertIn("ipsol_customer_conversation_app = 1", check["detail"])
        self.assertIn("reload", check["detail"])
        self.assertFalse(result["passed"])

    def test_layout_diagnoses_wrong_types_missing_migration_and_legacy_hosts(self):
        opportunity = self.metas["Opportunity"]
        opportunity.by_name["ipsol_conversation_tab"].fieldtype = "Section Break"
        opportunity.by_name.pop("ipsol_conversation")
        opportunity.by_name.update(Meta({"custom_customer_conversation": "Tab Break",
                                        "custom_customer_email_threads": "HTML"}).by_name)
        self.metas["Request for Quotation"].by_name.update(Meta({"custom_supplier_email_threads": "HTML"}).by_name)
        del self.metas["Purchase Receipt"]
        result = self.service.check()
        hosts = {row["doctype"]: row for row in result["conversation_hosts"]}
        self.assertEqual(set(hosts), set(DOCUMENT_TYPES))
        self.assertEqual(hosts["Opportunity"]["tab_type"], "Section Break")
        self.assertEqual(hosts["Opportunity"]["html_type"], "Missing")
        self.assertFalse(hosts["Opportunity"]["canonical_ready"])
        self.assertEqual(hosts["Opportunity"]["legacy_fields"], [
            {"fieldname": "custom_customer_conversation", "fieldtype": "Tab Break"},
            {"fieldname": "custom_customer_email_threads", "fieldtype": "HTML"},
        ])
        self.assertEqual(hosts["Request for Quotation"]["legacy_fields"], [
            {"fieldname": "custom_supplier_email_threads", "fieldtype": "HTML"}])
        self.assertEqual(hosts["Purchase Receipt"]["tab_type"], "Missing")
        self.assertFalse(self.finding(result, "Conversation field types")["passed"])

    def test_supplier_quotation_counter_schema_is_not_omitted(self):
        self.metas["Supplier Quotation"].by_name.pop("custom_supplier_unread")
        result = self.service.check()
        check = self.finding(result, "Supplier Quotation schema")
        self.assertFalse(check["passed"])
        self.assertIn("custom_supplier_unread", check["detail"])

    def test_missing_email_company_field_does_not_abort_diagnostics(self):
        self.metas["Email Account"].by_name.pop("ipsol_company")
        result = self.service.check()
        self.assertFalse(self.finding(result, "Email Account conversation company field")["passed"])
        self.assertEqual(result["outgoing_accounts"], [{"name": "Sales", "email_id": "sales@example.invalid"}])
        self.assertEqual(len(result["conversation_hosts"]), len(DOCUMENT_TYPES))
        account_query = next(call for call in self.frappe.get_list.call_args_list if call.args[0] == "Email Account")
        self.assertNotIn("ipsol_company", account_query.kwargs["fields"])

    def test_effective_server_script_state_uses_frappe_runtime_not_site_value(self):
        self.records["Server Script"] = [{"name": "Legacy Event", "script_type": "DocType Event",
                                           "reference_doctype": "Opportunity", "script": "SECRET-SCRIPT-BODY"}]
        for site_value, effective_value in ((1, False), (0, True)):
            with self.subTest(site_value=site_value, effective_value=effective_value):
                self.frappe.conf["server_script_enabled"] = site_value
                self.safe_exec.is_safe_exec_enabled.return_value = effective_value
                result = self.service.check()
                self.assertIs(result["server_scripts_enabled"], effective_value)
                self.assertEqual(self.finding(result, "Server Script execution")["passed"], effective_value)
                self.assertIn("bench configuration", result["server_scripts_note"])
                text = json.dumps(result)
                for secret in ("SECRET-KEY-MUST-NOT-LEAK", "SECRET-PASSWORD-MUST-NOT-LEAK", "SECRET-SCRIPT-BODY"):
                    self.assertNotIn(secret, text)
        self.assertEqual(self.safe_exec.is_safe_exec_enabled.call_count, 2)
        self.frappe.db.set_value.assert_not_called()
        self.frappe.get_doc.assert_not_called()
        self.frappe.enqueue.assert_not_called()
        self.frappe.sendmail.assert_not_called()

    def test_missing_runtime_checker_reports_unknown_instead_of_false(self):
        del self.safe_exec.is_safe_exec_enabled
        self.frappe.conf["server_script_enabled"] = 1
        result = self.service.check()
        self.assertIsNone(result["server_scripts_enabled"])
        self.assertFalse(self.finding(result, "Server Script execution")["passed"])

    def test_non_manager_cannot_read_deployment_metadata(self):
        self.frappe.get_roles.return_value = ["Sales User"]
        with self.assertRaisesRegex(PermissionError, "System Manager"):
            self.service.check()
        self.frappe.get_list.assert_not_called()
        self.frappe.get_meta.assert_not_called()
        self.frappe.db.exists.assert_not_called()


if __name__ == "__main__":
    unittest.main()
