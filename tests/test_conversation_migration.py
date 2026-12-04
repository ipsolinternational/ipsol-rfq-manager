"""Migration boundaries with durable local backups and a controlled SQL adapter."""
import base64
import copy
from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import re
import stat
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch


class Database:
    def __init__(self):
        self.exists = True
        self.columns = {"name": "varchar(140)", "custom_customer_read": "varchar(140)", "custom_rfq_read": "varchar(140)"}
        self.rows = []
        self.queries = []
        self.updates = []
        self.before_update = lambda: None
        self.commit = Mock(side_effect=AssertionError("Migration must not commit"))
        self.table_exists = Mock(side_effect=lambda doctype, cached=False: self.exists)
        self.describe = Mock(side_effect=lambda doctype: [(name, kind, "YES", "", None, "") for name, kind in self.columns.items()])

    def sql(self, query, values=(), as_dict=False):
        self.queries.append((query, values, as_dict))
        if query.startswith("SELECT"):
            self.assert_identifiers(query)
            fields = re.findall(r"`([^`]+)`", query.split(" FROM ")[0])
            after = values[0] if " WHERE " in query else None
            limit = values[-1]
            assert isinstance(limit, int) and 0 < limit <= 500
            selected = [row for row in sorted(self.rows, key=lambda row: row["name"]) if after is None or row["name"] > after][:limit]
            return [{field: row[field] for field in fields} for row in selected]
        if query.startswith("UPDATE"):
            self.assert_identifiers(query)
            self.before_update()
            fields = re.findall(r"`([^`]+)` = %s", query.split(" WHERE ")[0])
            assert len(values) == len(fields) + 1
            row = next(row for row in self.rows if row["name"] == values[-1])
            for field, value in zip(fields, values[:-1]):
                row[field] = str(value) if self.columns[field].startswith("varchar") else value
            self.updates.append((query, values))
            return []
        raise AssertionError("Unexpected migration SQL: " + query)

    @staticmethod
    def assert_identifiers(query):
        names = set(re.findall(r"`([^`]+)`", query))
        assert names <= {"name", "tabCommunication", "custom_customer_read", "custom_rfq_read"}


class ConversationMigrationTests(unittest.TestCase):
    def setUp(self):
        self.site = tempfile.TemporaryDirectory()
        self.addCleanup(self.site.cleanup)
        self.db = Database()
        frappe = types.ModuleType("frappe")
        frappe.db = self.db
        frappe.get_site_path = lambda *parts: str(Path(self.site.name).joinpath(*parts))
        path = Path(__file__).parents[1] / "ipsol_rfq_manager/conversation_migration.py"
        spec = importlib.util.spec_from_file_location("_conversation_migration_under_test", path)
        self.service = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"frappe": frappe}):
            spec.loader.exec_module(self.service)

    def backup_files(self):
        return list(Path(self.site.name).glob("private/files/ipsol-conversation-read-flags/*.jsonl"))

    def test_legacy_values_normalize_with_backups_before_updates(self):
        values = [(None, 0), ("", 0), ("  ", 0), ("true", 1), ("FALSE", 0), ("yes", 1), ("No", 0),
                  ("on", 1), ("off", 0), ("0.0", 0), ("1.0", 1), ("2", 1), ("-1", 1), ("mystery", 0)]
        self.db.rows = [{"name": f"MAIL-{index:03d}", "custom_customer_read": original, "custom_rfq_read": "1",
                         "content": "PRIVATE-EMAIL-CONTENT-MUST-NOT-BE-READ"} for index, (original, _) in enumerate(values)]
        backups_seen = []
        def before_update():
            files = self.backup_files()
            self.assertEqual(len(files), 1)
            backups_seen.append(files[0])
            self.assertEqual(len(files[0].read_text().splitlines()), len(values))
        self.db.before_update = before_update
        with self.assertLogs(self.service.__name__, level="WARNING"):
            result = self.service.prepare_legacy_read_flags()
        self.assertEqual(result["rows_changed"], len(values))
        self.assertEqual(result["values_changed"], len(values))
        self.assertEqual(result["unknown_values"], 1)
        self.assertEqual(len(backups_seen), len(values))
        self.assertEqual([row["custom_customer_read"] for row in self.db.rows], [str(expected) for _, expected in values])
        backup = Path(result["backup_files"][0])
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(backup.parent.stat().st_mode), 0o700)
        self.assertNotIn("PRIVATE-EMAIL-CONTENT", backup.read_text())
        audit = [json.loads(line) for line in backup.read_text().splitlines()]
        self.assertEqual(audit[0]["original"], {"type": "null", "value": None})
        self.assertEqual(audit[-1]["original"], {"type": "str", "value": "mystery"})
        self.db.commit.assert_not_called()

    def test_valid_flags_are_unchanged_without_backup(self):
        self.db.rows = [{"name": f"MAIL-{index:03d}", "custom_customer_read": value, "custom_rfq_read": value}
                        for index, value in enumerate((0, 1, "0", "1", False, True, Decimal("1.00"), b"0", b"1"))]
        originals = copy.deepcopy(self.db.rows)
        result = self.service.prepare_legacy_read_flags()
        self.assertEqual(result["rows_changed"], 0)
        self.assertEqual(result["backup_files"], [])
        self.assertEqual(self.db.rows, originals)
        self.assertEqual(self.db.updates, [])
        self.assertFalse(Path(self.site.name, "private").exists())

    def test_repeat_and_transaction_retry_reuse_deterministic_backup(self):
        self.db.rows = [{"name": "MAIL-1", "custom_customer_read": "yes", "custom_rfq_read": None}]
        originals = copy.deepcopy(self.db.rows)
        first = self.service.prepare_legacy_read_flags()
        repeated = self.service.prepare_legacy_read_flags()
        self.assertEqual(repeated["values_changed"], 0)
        self.assertEqual(repeated["backup_files"], [])
        # A surrounding transaction may roll back after a later schema failure.
        self.db.rows = originals
        retry = self.service.prepare_legacy_read_flags()
        self.assertEqual(retry["backup_files"], first["backup_files"])
        self.assertEqual(len(self.backup_files()), 1)

    def test_missing_table_and_columns_are_safe_noops(self):
        self.db.exists = False
        self.assertEqual(self.service.prepare_legacy_read_flags()["checked_fields"], [])
        self.db.describe.assert_not_called()
        self.db.exists = True
        self.db.columns = {"name": "varchar(140)"}
        self.assertEqual(self.service.prepare_legacy_read_flags()["checked_fields"], [])
        self.assertEqual(self.db.queries, [])
        self.assertEqual(self.backup_files(), [])

    def test_only_existing_allowlisted_column_is_changed(self):
        self.db.columns = {"name": "varchar(140)", "custom_rfq_read": "varchar(140)", "unrelated_flag": "varchar(140)"}
        self.db.rows = [{"name": "MAIL-1", "custom_rfq_read": "yes", "unrelated_flag": "KEEP"}]
        result = self.service.prepare_legacy_read_flags()
        self.assertEqual(result["checked_fields"], ["custom_rfq_read"])
        self.assertEqual(self.db.rows[0]["unrelated_flag"], "KEEP")
        self.assertEqual(result["values_changed"], 1)

    def test_unsupported_physical_types_stop_before_any_update(self):
        for kind in ("enum('no','yes')", "date", "datetime", "json", "set('yes','no')", "binary(1)", "bit(1)"):
            with self.subTest(kind=kind):
                self.db.columns["custom_rfq_read"] = kind
                self.db.rows = [{"name": "MAIL-1", "custom_customer_read": "yes", "custom_rfq_read": "no"}]
                with self.assertRaisesRegex(ValueError, "unsupported physical type"):
                    self.service.prepare_legacy_read_flags()
                self.assertEqual(self.db.queries, [])
                self.assertEqual(self.backup_files(), [])

    def test_invalid_bytes_are_preserved_exactly_and_unknown_stays_unread(self):
        original = b"\xff\x00\x01"
        self.db.rows = [{"name": "MAIL-1", "custom_customer_read": original, "custom_rfq_read": b"yes"}]
        with self.assertLogs(self.service.__name__, level="WARNING"):
            result = self.service.prepare_legacy_read_flags()
        records = [json.loads(line) for line in Path(result["backup_files"][0]).read_text().splitlines()]
        self.assertEqual(records[0]["original"]["encoding"], "base64")
        self.assertEqual(base64.b64decode(records[0]["original"]["value"]), original)
        self.assertEqual(self.db.rows[0]["custom_customer_read"], "0")
        self.assertEqual(self.db.rows[0]["custom_rfq_read"], "1")

    def test_generated_columns_are_rejected_before_backup_or_write(self):
        self.db.describe = Mock(return_value=[
            ("name", "varchar(140)", "NO", "PRI", None, ""),
            ("custom_customer_read", "varchar(140)", "YES", "", None, ""),
            ("custom_rfq_read", "tinyint(1)", "YES", "", None, "VIRTUAL GENERATED"),
        ])
        self.db.rows = [{"name": "MAIL-1", "custom_customer_read": "yes", "custom_rfq_read": 0}]
        with self.assertRaisesRegex(ValueError, "generated column"):
            self.service.prepare_legacy_read_flags()
        self.assertEqual(self.db.queries, [])
        self.assertEqual(self.backup_files(), [])

    def test_failed_durable_backup_prevents_database_updates(self):
        self.db.rows = [{"name": "MAIL-1", "custom_customer_read": "yes", "custom_rfq_read": None}]
        originals = copy.deepcopy(self.db.rows)
        with patch.object(self.service.os, "fsync", side_effect=OSError("Disk unavailable")):
            with self.assertRaisesRegex(OSError, "Disk unavailable"):
                self.service.prepare_legacy_read_flags()
        self.assertEqual(self.db.updates, [])
        self.assertEqual(self.db.rows, originals)
        self.assertEqual(self.backup_files(), [])

    def test_bounded_keyset_queries_and_names_are_parameterized(self):
        names = ["MAIL-1", "MAIL-2' OR 1=1 --", "MAIL-3", "MAIL-4", "MAIL-5"]
        self.db.rows = [{"name": name, "custom_customer_read": "yes", "custom_rfq_read": "0"} for name in names]
        with patch.object(self.service, "BATCH_SIZE", 2):
            result = self.service.prepare_legacy_read_flags()
        self.assertEqual(result["rows_changed"], 5)
        self.assertEqual(len(result["backup_files"]), 3)
        for query, values, _ in self.db.queries:
            self.assertNotIn("OR 1=1", query)
            self.assertNotIn("OFFSET", query)
            self.assertIsInstance(values, tuple)
            if query.startswith("SELECT"):
                self.assertIn("LIMIT %s FOR UPDATE", query)
                self.assertEqual(values[-1], 2)


if __name__ == "__main__":
    unittest.main()
