"""Strict MariaDB regression for legacy Communication checkbox conversion.

This exercises the shipped repair against an actual MariaDB service. Frappe's
small database/filesystem boundary is adapted; a full ERPNext site is not used.
Run only with IPSOL_MARIADB_TEST=1 against the disposable local CI database.
"""
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
DATABASE = "ipsol_migration_test"


class MariaDBBoundary:
    """Use real SQL, while rejecting commits and checking audit-before-update."""

    db_type = "mariadb"

    def __init__(self, connection, pymysql, site_path):
        self.connection = connection
        self.pymysql = pymysql
        self.site_path = site_path
        self.updates = []

    def table_exists(self, doctype, cached=False):
        with self.connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema=DATABASE() AND table_name=%s",
                ("tab" + doctype,),
            )
            return bool(cursor.fetchone()[0])

    def describe(self, doctype):
        if doctype != "Communication":
            raise AssertionError("The repair must only inspect Communication")
        with self.connection.cursor() as cursor:
            cursor.execute("DESCRIBE `tabCommunication`")
            return cursor.fetchall()

    def sql(self, query, values=None, as_dict=False, **kwargs):
        statement = query.lstrip().upper()
        if statement.startswith(("COMMIT", "ALTER", "DELETE", "DROP", "TRUNCATE")):
            raise AssertionError("Repair must not commit, change schema or delete rows")
        if statement.startswith("UPDATE"):
            # A file must already be flushed and readable before the first write.
            backups = list(self.site_path.glob("private/files/ipsol-conversation-read-flags/*.jsonl"))
            if not backups:
                raise AssertionError("Original values were not archived before UPDATE")
            for backup in backups:
                if stat.S_IMODE(backup.stat().st_mode) != 0o600:
                    raise AssertionError("Migration audit file must have private permissions")
                lines = backup.read_text(encoding="utf-8").splitlines()
                if not lines:
                    raise AssertionError("Audit file is empty before UPDATE")
                for line in lines:
                    json.loads(line)
            self.updates.append((query, values))
        cursor_type = self.pymysql.cursors.DictCursor if as_dict else self.pymysql.cursors.Cursor
        with self.connection.cursor(cursor_type) as cursor:
            cursor.execute(query, values)
            return cursor.fetchall()

    def commit(self):
        raise AssertionError("Migration hook must leave transaction handling to Frappe")


@unittest.skipUnless(os.environ.get("IPSOL_MARIADB_TEST") == "1", "Disposable MariaDB CI service only")
class ConversationMariaDBTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import pymysql
        cls.pymysql = pymysql
        # Deliberately fixed local destination and database. No production URL,
        # connection string, table prefix or database override is accepted.
        cls.connection = pymysql.connect(
            host="127.0.0.1", port=3306, user="ipsol_test", database=DATABASE,
            password=os.environ["IPSOL_TEST_DB_PASSWORD"], charset="utf8mb4",
            autocommit=False,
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
        self.tempdir = tempfile.TemporaryDirectory(prefix="ipsol-mariadb-regression-")
        self.addCleanup(self.tempdir.cleanup)
        self.site_path = Path(self.tempdir.name)
        self.db = MariaDBBoundary(self.connection, self.pymysql, self.site_path)
        frappe = types.ModuleType("frappe")
        frappe.db = self.db
        frappe.get_site_path = lambda *parts: str(self.site_path.joinpath(*parts))
        frappe.ValidationError = ValueError
        frappe.throw = lambda message, *args, **kwargs: (_ for _ in ()).throw(ValueError(message))
        frappe._ = lambda value: value
        modules = patch.dict(sys.modules, {"frappe": frappe})
        modules.start()
        self.addCleanup(modules.stop)
        source = ROOT / "ipsol_rfq_manager/conversation_migration.py"
        spec = importlib.util.spec_from_file_location("_conversation_migration_real_mariadb", source)
        self.repair = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.repair)
        # Exercise the subsequent keyset SELECT as well as the first page.
        self.repair.BATCH_SIZE = 5
        self.execute("DROP TABLE IF EXISTS `tabCommunication`")

    def tearDown(self):
        self.connection.rollback()
        self.execute("DROP TABLE IF EXISTS `tabCommunication`")

    def execute(self, query, values=None):
        with self.connection.cursor() as cursor:
            cursor.execute(query, values)
            return cursor.fetchall()

    def create_table(self, customer_type, supplier_type=None):
        supplier = ", `custom_rfq_read` " + supplier_type if supplier_type else ""
        self.execute(
            "CREATE TABLE `tabCommunication` ("
            "`name` varchar(140) PRIMARY KEY, "
            "`custom_customer_read` " + customer_type + supplier + ", "
            "`content` longtext, `modified` datetime(6)"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
        )

    def insert(self, name, customer, supplier=None, both=False):
        values = [name, customer]
        columns = "`name`, `custom_customer_read`"
        if both:
            columns += ", `custom_rfq_read`"
            values.append(supplier)
        values += ["UNMODIFIED EMAIL BODY " + name, "2026-12-04 12:00:00.000000"]
        columns += ", `content`, `modified`"
        self.execute(
            "INSERT INTO `tabCommunication` (" + columns + ") VALUES (" + ", ".join(["%s"] * len(values)) + ")",
            tuple(values),
        )

    def assert_audit(self, result):
        self.assertGreater(result["values_changed"], 0)
        self.assertTrue(result["backup_files"])
        for filename in result["backup_files"]:
            backup = Path(filename)
            self.assertTrue(backup.is_relative_to(self.site_path / "private"))
            self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
            self.assertNotIn("UNMODIFIED EMAIL BODY", backup.read_text(encoding="utf-8"))

    def test_strict_legacy_text_conversion_fails_then_repair_allows_exact_ddl(self):
        self.create_table("varchar(32) NULL", "varchar(32) NULL")
        cases = [
            ("true", 1), ("false", 0), (" YES ", 1), ("no", 0),
            ("on", 1), ("off", 0), ("", 0), ("   ", 0), (None, 0),
            ("0", 0), ("1", 1), ("0.0", 0), ("1.0", 1),
            ("2", 1), ("-1", 1), ("unknown-legacy-value", 0),
        ]
        expected = {}
        for index, (value, flag) in enumerate(cases):
            name = f"C{index:03d}"
            self.insert(name, value, value, both=True)
            expected[name] = (flag, flag)
        self.connection.commit()
        original_content = self.execute("SELECT name, content, modified FROM `tabCommunication` ORDER BY name")
        exact_ddl = "ALTER TABLE `tabCommunication` MODIFY `custom_customer_read` tinyint(4) NOT NULL DEFAULT 0"
        with self.assertRaises(self.pymysql.MySQLError) as error:
            self.execute(exact_ddl)
        self.assertIn(error.exception.args[0], (1265, 1292, 1366, 1138))
        self.connection.rollback()

        result = self.repair.prepare_legacy_read_flags()
        self.assert_audit(result)
        self.assertEqual(result["unknown_values"], 2)
        self.execute(exact_ddl)
        self.execute("ALTER TABLE `tabCommunication` MODIFY `custom_rfq_read` tinyint(4) NOT NULL DEFAULT 0")
        rows = self.execute("SELECT name, custom_customer_read, custom_rfq_read FROM `tabCommunication` ORDER BY name")
        self.assertEqual({name: (customer, supplier) for name, customer, supplier in rows}, expected)
        self.assertEqual(self.execute("SELECT name, content, modified FROM `tabCommunication` ORDER BY name"), original_content)
        archive_count = len(list(self.site_path.rglob("*.jsonl")))
        update_count = len(self.db.updates)
        rerun = self.repair.prepare_legacy_read_flags()
        self.assertEqual(rerun["values_changed"], 0)
        self.assertEqual(len(self.db.updates), update_count)
        self.assertEqual(len(list(self.site_path.rglob("*.jsonl"))), archive_count)

    def test_nullable_numeric_column_is_repaired_without_requiring_supplier_column(self):
        self.create_table("tinyint(4) NULL")
        for name, value in (("ZERO", 0), ("ONE", 1), ("NULL", None)):
            self.insert(name, value)
        self.connection.commit()
        result = self.repair.prepare_legacy_read_flags()
        self.assert_audit(result)
        self.assertEqual(result["values_changed"], 1)
        self.assertEqual(result["checked_fields"], ["custom_customer_read"])
        self.execute("ALTER TABLE `tabCommunication` MODIFY `custom_customer_read` tinyint(4) NOT NULL DEFAULT 0")
        self.assertEqual(dict(self.execute("SELECT name, custom_customer_read FROM `tabCommunication`")), {"ZERO": 0, "ONE": 1, "NULL": 0})

    def test_valid_checkbox_columns_do_not_write_or_create_audit_files(self):
        self.create_table("tinyint(4) NOT NULL DEFAULT 0", "tinyint(4) NOT NULL DEFAULT 0")
        self.insert("ZERO", 0, 1, both=True)
        self.insert("ONE", 1, 0, both=True)
        self.connection.commit()
        result = self.repair.prepare_legacy_read_flags()
        self.assertEqual(result["values_changed"], 0)
        self.assertEqual(result["rows_changed"], 0)
        self.assertEqual(self.db.updates, [])
        self.assertEqual(list(self.site_path.rglob("*.jsonl")), [])

    def test_normalization_does_not_commit_the_callers_transaction(self):
        self.create_table("varchar(32) NULL")
        self.insert("ROLLBACK", "true")
        self.connection.commit()
        result = self.repair.prepare_legacy_read_flags()
        self.assert_audit(result)
        self.assertEqual(self.execute("SELECT custom_customer_read FROM `tabCommunication`")[0][0], "1")
        self.connection.rollback()
        self.assertEqual(self.execute("SELECT custom_customer_read FROM `tabCommunication`")[0][0], "true")


if __name__ == "__main__":
    if os.environ.get("IPSOL_MARIADB_TEST") != "1":
        raise SystemExit("Refusing to run: requires IPSOL_MARIADB_TEST=1 and the disposable local CI MariaDB service.")
    unittest.main()
