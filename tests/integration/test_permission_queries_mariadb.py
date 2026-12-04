"""Execute the shipped operational permission hooks against real MariaDB SQL.

Only the Frappe permission/metadata boundary is stubbed. The returned conditions
run on seeded, disposable tables in the fixed local CI test database. No ERPNext
site, production credentials, schema or data are used.
"""
import importlib.util
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
DATABASE = "ipsol_migration_test"
COMPANY_A = "IPSOL O'Brien Test"
COMPANY_B = "NIKEON Test"
COMPANY_C = "Other Test"
ADMIN = "Administrator"
BUYER = "buyer@example.invalid"
MANAGER = "manager@example.invalid"
DENIED = "no-company@example.invalid"
NO_SOURCES = "no-sources@example.invalid"
SALES_USER = "sales@example.invalid"


@unittest.skipUnless(os.environ.get("IPSOL_MARIADB_TEST") == "1", "Disposable MariaDB CI service only")
class PermissionQueriesMariaDBTests(unittest.TestCase):
    TABLES = ("IPSOL Shipment", "IPSOL Sales Activity", "IPSOL Intercompany Deal")
    REFERENCES = {"Lead", "Opportunity", "Quotation", "Sales Order", "Request for Quotation",
                  "Supplier Quotation", "Purchase Order", "IPSOL Shipment"}
    ALL_SOURCES = {
        "Sales Order": ["SO-A", "SO-A-HIDDEN", "SO-B"],
        "Purchase Order": ["PO-A", "PO-A-HIDDEN", "PO-B"],
        "Opportunity": ["OPP-A", "OPP-A-HIDDEN", "OPP-B"],
        "Quotation": ["QT-A", "QT-B", "QT-C", "QT-HIDDEN"],
    }

    @classmethod
    def setUpClass(cls):
        import pymysql
        cls.pymysql = pymysql
        cls.connection = pymysql.connect(
            host="127.0.0.1", port=3306, user="ipsol_test", database=DATABASE,
            password=os.environ["IPSOL_TEST_DB_PASSWORD"], charset="utf8mb4", autocommit=False,
        )
        with cls.connection.cursor() as cursor:
            cursor.execute("SELECT DATABASE()")
            if cursor.fetchone()[0] != DATABASE:
                raise AssertionError("Refusing to operate outside the disposable test database")
            cursor.execute("SET SESSION sql_mode='STRICT_ALL_TABLES,NO_ZERO_DATE,NO_ZERO_IN_DATE,NO_ENGINE_SUBSTITUTION'")

    @classmethod
    def tearDownClass(cls):
        cls.connection.close()

    def setUp(self):
        self.connection.rollback()
        self.companies = {BUYER: [COMPANY_A], MANAGER: [COMPANY_A, COMPANY_B], DENIED: [],
                          NO_SOURCES: [COMPANY_A, COMPANY_B], SALES_USER: [COMPANY_A, COMPANY_B]}
        # Include readable source documents from a company the buyer cannot
        # access, so the SQL company boundary is tested independently of source
        # permissions (for example, when a document was explicitly shared).
        allowed = {"Sales Order": ["SO-A", "SO-B"], "Purchase Order": ["PO-A", "PO-B"],
                   "Opportunity": ["OPP-A", "OPP-B"], "Quotation": ["QT-A", "QT-B", "QT-C"]}
        self.source_access = {ADMIN: self.ALL_SOURCES, BUYER: allowed, MANAGER: allowed,
                              DENIED: self.ALL_SOURCES, NO_SOURCES: {}, SALES_USER: self.ALL_SOURCES}
        self.roles = {ADMIN: ["System Manager"], BUYER: ["Purchase User"],
                      MANAGER: ["IPSOL Costing Manager"], DENIED: ["IPSOL Costing Manager"],
                      NO_SOURCES: ["IPSOL Costing Manager"], SALES_USER: ["Sales User"]}
        self.frappe = types.ModuleType("frappe")
        self.frappe.session = types.SimpleNamespace(user=ADMIN)
        self.frappe.whitelist = lambda *args, **kwargs: lambda function: function
        self.frappe.db = types.SimpleNamespace(
            escape=self.connection.escape,
            exists=lambda doctype, name: doctype == "DocType" and name in self.REFERENCES,
        )
        self.frappe.get_roles = lambda user=None: self.roles.get(user or self.frappe.session.user, [])
        self.frappe.has_permission = lambda doctype, permission, user=None, **kwargs: doctype in self.REFERENCES

        def get_list(doctype, *, pluck, limit_page_length, user=None):
            if pluck != "name" or limit_page_length != 0:
                raise AssertionError("Unexpected permission boundary call")
            user = user or self.frappe.session.user
            if doctype == "Company":
                return list(self.companies.get(user, []))
            return list(self.source_access.get(user, {}).get(doctype, []))

        self.frappe.get_list = get_list
        utils = types.ModuleType("frappe.utils")
        for name in ("getdate", "today", "now_datetime"):
            setattr(utils, name, lambda *args, **kwargs: None)
        utils.cint = lambda value: int(value or 0)
        # Load the actual shared helper and each hook, preserving their normal
        # imports. Only Frappe services unused by the SQL engine are substituted.
        package = types.ModuleType("ipsol_rfq_manager")
        package.__path__ = [str(ROOT / "ipsol_rfq_manager")]
        modules = patch.dict(sys.modules, {"frappe": self.frappe, "frappe.utils": utils,
                                           "ipsol_rfq_manager": package})
        modules.start()
        self.addCleanup(modules.stop)
        for name in ("operations_domain", "operations_common", "execution", "sales_management", "intercompany"):
            fullname = "ipsol_rfq_manager." + name
            spec = importlib.util.spec_from_file_location(fullname, ROOT / "ipsol_rfq_manager" / (name + ".py"))
            module = importlib.util.module_from_spec(spec)
            sys.modules[fullname] = module
            spec.loader.exec_module(module)
            setattr(self, name, module)
        self.hooks = {
            "IPSOL Shipment": self.execution,
            "IPSOL Sales Activity": self.sales_management,
            "IPSOL Intercompany Deal": self.intercompany,
        }
        self.drop_tables()
        self.seed_tables()

    def tearDown(self):
        self.connection.rollback()
        self.drop_tables()

    def sql(self, statement, values=None):
        with self.connection.cursor() as cursor:
            cursor.execute(statement, values)
            return cursor.fetchall()

    def drop_tables(self):
        for doctype in self.TABLES:
            self.sql("DROP TABLE IF EXISTS `tab" + doctype + "`")

    def seed(self, doctype, columns, rows):
        fields = "`name` varchar(140) PRIMARY KEY, " + ", ".join("`" + field + "` varchar(140)" for field in columns)
        self.sql("CREATE TABLE `tab" + doctype + "` (" + fields + ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4")
        placeholders = ", ".join(["%s"] * (len(columns) + 1))
        for row in rows:
            self.sql("INSERT INTO `tab" + doctype + "` VALUES (" + placeholders + ")", row)

    def seed_tables(self):
        self.seed("IPSOL Shipment", ("company", "sales_order", "purchase_order"), [
            ("SHIP-A", COMPANY_A, "SO-A", "PO-A"),
            ("SHIP-A-NO-PO", COMPANY_A, "SO-A", None),
            ("SHIP-A-HIDDEN-SO", COMPANY_A, "SO-A-HIDDEN", "PO-A"),
            ("SHIP-A-HIDDEN-PO", COMPANY_A, "SO-A", "PO-A-HIDDEN"),
            ("SHIP-B", COMPANY_B, "SO-B", "PO-B"),
        ])
        self.seed("IPSOL Sales Activity", ("company", "reference_doctype", "reference_name"), [
            ("ACT-A", COMPANY_A, "Opportunity", "OPP-A"),
            ("ACT-A-HIDDEN", COMPANY_A, "Opportunity", "OPP-A-HIDDEN"),
            ("ACT-A-QUOTE", COMPANY_A, "Quotation", "QT-A"),
            ("ACT-B", COMPANY_B, "Opportunity", "OPP-B"),
        ])
        self.seed("IPSOL Intercompany Deal", ("selling_company", "buying_company", "source_quotation", "customer_quotation"), [
            ("DEAL-AB", COMPANY_A, COMPANY_B, "QT-A", "QT-B"),
            ("DEAL-AB-NO-CUSTOMER", COMPANY_A, COMPANY_B, "QT-A", None),
            ("DEAL-AC", COMPANY_A, COMPANY_C, "QT-A", "QT-C"),
            ("DEAL-CA", COMPANY_C, COMPANY_A, "QT-C", "QT-A"),
            ("DEAL-AB-HIDDEN-SOURCE", COMPANY_A, COMPANY_B, "QT-HIDDEN", "QT-B"),
            ("DEAL-AB-HIDDEN-CUSTOMER", COMPANY_A, COMPANY_B, "QT-A", "QT-HIDDEN"),
        ])
        self.connection.commit()

    def visible(self, doctype, user=None):
        predicate = self.hooks[doctype].permission_query_conditions(user)
        rows = self.sql("SELECT `name` FROM `tab" + doctype + "` WHERE (" + predicate + ") ORDER BY `name`")
        return {row[0] for row in rows}

    def test_original_empty_company_fragment_reproduces_1064_for_all_three_hooks(self):
        for doctype, module in self.hooks.items():
            with self.subTest(doctype=doctype), patch.object(module, "company_query", return_value=""):
                with self.assertRaises(self.pymysql.MySQLError) as error:
                    self.visible(doctype, ADMIN)
                self.assertEqual(error.exception.args[0], 1064)

    def test_administrator_predicates_execute_and_return_permitted_rows(self):
        expected = {"IPSOL Shipment": 5, "IPSOL Sales Activity": 4, "IPSOL Intercompany Deal": 6}
        for doctype, count in expected.items():
            with self.subTest(doctype=doctype):
                self.assertEqual(len(self.visible(doctype, ADMIN)), count)

    def test_named_user_shipment_and_activity_company_and_source_permissions(self):
        expected = {"IPSOL Shipment": {"SHIP-A", "SHIP-A-NO-PO"},
                    "IPSOL Sales Activity": {"ACT-A", "ACT-A-QUOTE"}}
        for doctype, names in expected.items():
            with self.subTest(doctype=doctype):
                self.assertEqual(self.visible(doctype, BUYER), names)
                self.frappe.session.user = BUYER
                self.assertEqual(self.visible(doctype), names)

    def test_intercompany_requires_both_companies_and_both_quote_permissions(self):
        self.assertEqual(self.visible("IPSOL Intercompany Deal", MANAGER), {"DEAL-AB", "DEAL-AB-NO-CUSTOMER"})
        self.roles[BUYER] = ["IPSOL Costing Manager"]
        self.assertEqual(self.visible("IPSOL Intercompany Deal", BUYER), set())

    def test_no_allowed_companies_denies_rows_even_when_sources_are_readable(self):
        for doctype in self.TABLES:
            with self.subTest(doctype=doctype):
                self.assertEqual(self.visible(doctype, DENIED), set())

    def test_no_source_access_denies_rows_without_invalid_empty_in_clauses(self):
        for doctype in self.TABLES:
            with self.subTest(doctype=doctype):
                self.assertEqual(self.visible(doctype, NO_SOURCES), set())

    def test_intercompany_role_gate_remains_in_effect(self):
        self.assertEqual(self.visible("IPSOL Intercompany Deal", SALES_USER), set())


if __name__ == "__main__":
    if os.environ.get("IPSOL_MARIADB_TEST") != "1":
        raise SystemExit("Refusing to run: requires IPSOL_MARIADB_TEST=1 and the disposable local CI MariaDB service.")
    unittest.main()
