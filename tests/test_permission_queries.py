"""Exercise actual permission-query hooks and their shared Company predicate.

Frappe access/escaping are boundaries; company_query itself is never replaced.
SQLite executes the generated standard-SQL expressions to verify syntax and
allow/deny behavior. This is not a MariaDB or live Frappe permission test.
"""
import importlib.util
from pathlib import Path
import sqlite3
import sys
import types
import unittest
from unittest.mock import Mock, patch


APP = Path(__file__).parents[1] / "ipsol_rfq_manager"
STAFF = "staff@example.invalid"


def load_source(name, filename):
    spec = importlib.util.spec_from_file_location(name, APP / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PermissionQueryTests(unittest.TestCase):
    def setUp(self):
        self.rows = {
            "Administrator": {"Company": [], "Opportunity": ["OP-1"], "Quotation": ["QT-1", "QT-2"],
                              "Sales Order": ["SO-1"], "Purchase Order": ["PO-1"]},
            STAFF: {"Company": ["IPSOL", "NIKEON"], "Opportunity": ["OP-1"], "Quotation": ["QT-1", "QT-2"],
                    "Sales Order": ["SO-1"], "Purchase Order": ["PO-1"]},
        }
        self.roles = {"Administrator": ["System Manager"], STAFF: ["IPSOL Costing Manager"]}
        self.denied = {"Administrator": set(), STAFF: set()}
        self.missing_types = set()
        self.frappe = types.ModuleType("frappe")
        self.frappe.session = types.SimpleNamespace(user="Administrator")
        self.frappe.whitelist = lambda *args, **kwargs: lambda function: function

        def user_or_session(user):
            return user or self.frappe.session.user

        def get_list(doctype, **kwargs):
            self.assertEqual(kwargs.get("pluck"), "name")
            self.assertEqual(kwargs.get("limit_page_length"), 0)
            return list(self.rows[user_or_session(kwargs.get("user"))].get(doctype, []))

        self.frappe.get_list = Mock(side_effect=get_list)
        self.frappe.get_all = Mock(side_effect=AssertionError("Permission queries must not bypass user-filtered lists"))
        self.frappe.has_permission = Mock(side_effect=lambda doctype, permission, user=None, **kwargs:
                                           permission == "read" and doctype not in self.denied[user_or_session(user)])
        self.frappe.get_roles = Mock(side_effect=lambda user=None: self.roles[user_or_session(user)])
        self.frappe.db = types.SimpleNamespace(
            exists=Mock(side_effect=lambda doctype, name: doctype == "DocType" and name not in self.missing_types),
            # Frappe owns dialect-specific escaping. Use SQL-standard escaping
            # at this boundary so SQLite can evaluate the resulting predicates.
            escape=Mock(side_effect=lambda value: "'" + value.replace("'", "''") + "'"),
        )
        utils = types.ModuleType("frappe.utils")
        utils.cint = lambda value: int(value or 0)
        utils.getdate = lambda value=None: value
        utils.now_datetime = lambda: None
        utils.today = lambda: "2026-12-04"
        self.boundary = patch.dict(sys.modules, {"frappe": self.frappe, "frappe.utils": utils})
        self.boundary.start()
        self.addCleanup(self.boundary.stop)
        self.common = load_source("_permission_common_under_test", "operations_common.py")
        self.common_import = patch.dict(sys.modules, {"ipsol_rfq_manager.operations_common": self.common})
        self.common_import.start()
        self.addCleanup(self.common_import.stop)
        self.services = {
            name: load_source("_permission_" + name + "_under_test", name + ".py")
            for name in ("execution", "sales_management", "intercompany")
        }
        for service in self.services.values():
            self.assertIs(service.company_query, self.common.company_query)
        self.sql = sqlite3.connect(":memory:")
        self.addCleanup(self.sql.close)

    def condition(self, service, user=None):
        value = self.services[service].permission_query_conditions(user)
        self.assertTrue(value.strip())
        self.assertNotRegex(value, r"\(\s*\)", "An empty parenthesized predicate or IN list is invalid SQL")
        return value

    def allows(self, condition, **changes):
        row = dict(company="IPSOL", sales_order="SO-1", purchase_order="PO-1",
                   reference_doctype="Opportunity", reference_name="OP-1",
                   selling_company="NIKEON", buying_company="IPSOL",
                   source_quotation="QT-1", customer_quotation="QT-2")
        row.update(changes)
        columns = ", ".join(f'? AS "{field}"' for field in row)
        return self.sql.execute(f"SELECT 1 FROM (SELECT {columns}) WHERE {condition}", tuple(row.values())).fetchone() is not None

    def test_administrator_company_predicate_is_composable_and_does_not_query_company_list(self):
        self.frappe.session.user = STAFF
        condition = self.common.company_query(user="Administrator")
        self.assertEqual(condition, "1=1")
        self.assertTrue(self.allows(condition, company="Any Company"))
        self.frappe.get_list.assert_not_called()

    def test_administrator_session_fallback_uses_the_same_composable_predicate(self):
        self.assertEqual(self.common.company_query(), "1=1")
        for name in self.services:
            with self.subTest(service=name):
                self.assertTrue(self.allows(self.condition(name)))
        self.assertFalse(any(call.args[0] == "Company" for call in self.frappe.get_list.call_args_list))

    def test_explicit_named_user_keeps_company_restrictions_even_in_administrator_session(self):
        condition = self.common.company_query(user=STAFF)
        self.assertTrue(self.allows(condition, company="IPSOL"))
        self.assertTrue(self.allows(condition, company="NIKEON"))
        self.assertFalse(self.allows(condition, company="Other Company"))
        self.assertFalse(self.allows(condition, company=None))
        self.frappe.get_list.assert_called_once_with("Company", pluck="name", limit_page_length=0, user=STAFF)

    def test_named_user_session_fallback_applies_company_and_parent_permissions(self):
        self.frappe.session.user = STAFF
        self.rows[STAFF]["Company"] = ["IPSOL"]
        self.assertTrue(self.allows(self.common.company_query()))
        self.assertFalse(self.allows(self.common.company_query(), company="NIKEON"))
        condition = self.condition("sales_management")
        self.assertTrue(self.allows(condition))
        self.assertFalse(self.allows(condition, company="NIKEON"))
        self.assertFalse(self.allows(condition, reference_name="OP-HIDDEN"))

    def test_empty_company_access_is_valid_deny_for_every_service(self):
        self.rows[STAFF]["Company"] = []
        self.assertEqual(self.common.company_query(user=STAFF), "1=0")
        for name in self.services:
            with self.subTest(service=name):
                condition = self.condition(name, STAFF)
                self.assertFalse(self.allows(condition))
                self.assertFalse(self.allows(condition, company=None, selling_company=None, buying_company=None))

    def test_administrator_shipment_query_keeps_order_visibility_checks(self):
        condition = self.condition("execution", "Administrator")
        self.assertTrue(self.allows(condition, company="Any Company"))
        self.assertFalse(self.allows(condition, sales_order="SO-HIDDEN"))
        self.assertFalse(self.allows(condition, purchase_order="PO-HIDDEN"))
        self.assertTrue(self.allows(condition, sales_order=None))
        self.assertTrue(self.allows(condition, purchase_order=""))

    def test_administrator_activity_query_keeps_reference_type_and_name_checks(self):
        condition = self.condition("sales_management", "Administrator")
        self.assertTrue(self.allows(condition, company="Any Company"))
        self.assertTrue(self.allows(condition, reference_doctype="Quotation", reference_name="QT-1"))
        self.assertFalse(self.allows(condition, reference_name="OP-HIDDEN"))
        self.assertFalse(self.allows(condition, reference_doctype="Lead", reference_name="OP-1"))

    def test_administrator_intercompany_query_keeps_both_quotation_checks(self):
        condition = self.condition("intercompany", "Administrator")
        self.assertTrue(self.allows(condition, selling_company="Any Seller", buying_company="Any Buyer"))
        self.assertFalse(self.allows(condition, source_quotation="QT-HIDDEN"))
        self.assertFalse(self.allows(condition, customer_quotation="QT-HIDDEN"))
        self.assertTrue(self.allows(condition, customer_quotation=""))
        self.assertTrue(self.allows(condition, customer_quotation=None))

    def test_named_user_requires_company_and_visible_parent_documents(self):
        shipment = self.condition("execution", STAFF)
        self.assertTrue(self.allows(shipment))
        self.assertFalse(self.allows(shipment, company="Other Company"))
        self.assertFalse(self.allows(shipment, sales_order="SO-HIDDEN"))
        self.assertFalse(self.allows(shipment, purchase_order="PO-HIDDEN"))
        activity = self.condition("sales_management", STAFF)
        self.assertTrue(self.allows(activity))
        self.assertFalse(self.allows(activity, company="Other Company"))
        self.assertFalse(self.allows(activity, reference_name="OP-HIDDEN"))
        intercompany = self.condition("intercompany", STAFF)
        self.assertTrue(self.allows(intercompany))
        self.assertFalse(self.allows(intercompany, selling_company="Other Company"))
        self.assertFalse(self.allows(intercompany, buying_company="Other Company"))
        self.assertFalse(self.allows(intercompany, source_quotation="QT-HIDDEN"))
        self.assertFalse(self.allows(intercompany, customer_quotation="QT-HIDDEN"))
        self.assertTrue(all(call.kwargs["user"] == STAFF for call in self.frappe.get_list.call_args_list))

    def test_empty_parent_lists_never_produce_empty_sql_and_deny_linked_records(self):
        for user in ("Administrator", STAFF):
            with self.subTest(user=user):
                companies = self.rows[user]["Company"]
                self.rows[user] = {"Company": companies}
                for name in self.services:
                    condition = self.condition(name, user)
                    self.assertFalse(self.allows(condition), name)
                # Shipment links are individually optional. With no readable
                # parents, blank links remain allowed by the existing policy.
                shipment = self.condition("execution", user)
                self.assertTrue(self.allows(shipment, sales_order=None, purchase_order=""))

    def test_doctype_read_denials_are_preserved_and_do_not_fetch_hidden_lists(self):
        self.denied[STAFF].update({"Sales Order", "Opportunity", "Quotation"})
        shipment = self.condition("execution", STAFF)
        self.assertFalse(self.allows(shipment))
        self.assertTrue(self.allows(shipment, sales_order=""))
        activity = self.condition("sales_management", STAFF)
        self.assertFalse(self.allows(activity))
        self.assertTrue(self.allows(activity, reference_doctype="Purchase Order", reference_name="PO-1"))
        self.assertEqual(self.condition("intercompany", STAFF), "1=0")
        fetched = {call.args[0] for call in self.frappe.get_list.call_args_list}
        self.assertTrue({"Sales Order", "Opportunity", "Quotation"}.isdisjoint(fetched))

    def test_missing_reference_doctype_does_not_add_an_activity_allow_clause(self):
        self.missing_types.add("Opportunity")
        condition = self.condition("sales_management", STAFF)
        self.assertFalse(self.allows(condition))
        self.assertTrue(self.allows(condition, reference_doctype="Quotation", reference_name="QT-1"))
        self.assertFalse(any(call.args[0] == "Opportunity" for call in self.frappe.get_list.call_args_list))

    def test_intercompany_role_denial_remains_unconditional(self):
        self.roles[STAFF] = ["Sales Manager"]
        condition = self.condition("intercompany", STAFF)
        self.assertEqual(condition, "1=0")
        self.assertFalse(self.allows(condition))
        self.frappe.get_list.assert_not_called()

    def test_names_with_quotes_are_escaped_and_remain_exact_matches(self):
        company = "NIKEON's UAE"
        source = "DOC'); OR 1=1 --"
        self.rows[STAFF] = {"Company": [company], "Opportunity": [source], "Quotation": [source],
                            "Sales Order": [source], "Purchase Order": [source]}
        row = dict(company=company, selling_company=company, buying_company=company,
                   sales_order=source, purchase_order=source, reference_name=source,
                   source_quotation=source, customer_quotation=source)
        for name in self.services:
            with self.subTest(service=name):
                condition = self.condition(name, STAFF)
                self.assertTrue(self.allows(condition, **row))
                wrong = dict(row, company="Other", selling_company="Other")
                self.assertFalse(self.allows(condition, **wrong))
                if name == "execution":
                    wrong = dict(row, sales_order="DOC")
                elif name == "sales_management":
                    wrong = dict(row, reference_name="DOC")
                else:
                    wrong = dict(row, source_quotation="DOC")
                self.assertFalse(self.allows(condition, **wrong))
        escaped = {call.args[0] for call in self.frappe.db.escape.call_args_list}
        self.assertIn(company, escaped)
        self.assertIn(source, escaped)


if __name__ == "__main__":
    unittest.main()
