"""Registration and pinned upstream field contracts (no live-site assertions)."""
import ast
import json
from pathlib import Path
import subprocess
import sys
import unittest
from ipsol_rfq_manager import hooks

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = json.loads((ROOT / 'tests/fixtures/v16_contracts.json').read_text())


class ReleaseContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = subprocess.run([sys.executable, str(ROOT / 'tests/schema_snapshot.py')], cwd=ROOT,
                                capture_output=True, text=True, check=True)
        cls.schema = json.loads(result.stdout)

    def test_migration_is_structurally_idempotent(self):
        self.assertTrue(self.schema['idempotent'])

    def test_all_11_transaction_tabs_and_counters_provisioned(self):
        for dt in hooks.CONVERSATION_DOCTYPES:
            fields = self.schema['custom_fields'][dt]
            for name in ('ipsol_conversation_tab', 'ipsol_conversation', 'custom_unread_emails', 'custom_emails_today', 'custom_supplier_unread'):
                self.assertIn(name, fields, (dt, name))
            self.assertIn('public/js/unified_conversations.js', hooks.doctype_js[dt])
            self.assertIn('public/js/conversation_email_renderer.js', hooks.doctype_js[dt])
            self.assertLess(hooks.doctype_js[dt].index('public/js/conversation_email_renderer.js'),
                            hooks.doctype_js[dt].index('public/js/unified_conversations.js'))
            self.assertIn(dt, hooks.doctype_list_js)

    def test_costing_and_intercompany_roles_exclude_customer_sales_users(self):
        for dt in ('IPSOL Confidential Costing', 'IPSOL Actual Cost', 'IPSOL Intercompany Deal'):
            roles = {p['role'] for p in self.schema['doctypes'][dt]['permissions']}
            self.assertNotIn('Sales User', roles)
            self.assertNotIn('Sales Manager', roles)
            self.assertNotIn('Customer', roles)
            self.assertIn('IPSOL Costing Manager', roles)

    def test_no_private_cost_fields_added_to_customer_print_documents(self):
        for dt in ('Quotation', 'Quotation Item', 'Sales Order', 'Sales Order Item'):
            for name, field in self.schema['custom_fields'].get(dt, {}).items():
                if any(token in name for token in ('costing', 'profit', 'margin', 'target', 'opportunity_item')):
                    self.assertEqual(field.get('print_hide'), 1, (dt, name))

    def test_native_line_sources_exist_in_pinned_v16(self):
        for dt, names in {'Sales Order Item': ['quotation_item', 'prevdoc_docname', 'stock_qty', 'conversion_factor'],
                          'Purchase Order Item': ['supplier_quotation_item', 'supplier_quotation', 'sales_order', 'sales_order_item'],
                          'Supplier Quotation Item': ['request_for_quotation_item', 'request_for_quotation', 'base_net_rate'],
                          'Quotation': ['opportunity', 'currency', 'conversion_rate']}.items():
            for name in names: self.assertIn(name, CONTRACTS['doctypes'][dt], (dt, name))

    def test_all_registered_assets_and_backend_functions_exist(self):
        paths = []
        for values in hooks.doctype_js.values():
            for value in values if isinstance(values, list) else [values]:
                self.assertTrue((ROOT / 'ipsol_rfq_manager' / value).is_file(), value)
        for events in hooks.doc_events.values():
            for value in events.values(): paths.extend(value if isinstance(value, list) else [value])
        paths.extend(hooks.override_whitelisted_methods.values())
        paths.extend(hooks.permission_query_conditions.values())
        paths.extend(hooks.has_permission.values())
        paths.extend(hooks.scheduler_events['daily'])
        for values in hooks.scheduler_events['cron'].values(): paths.extend(values)
        paths += [hooks.before_migrate, hooks.after_install, hooks.after_migrate, hooks.extend_bootinfo]
        for path in paths:
            module, function = path.rsplit('.', 1)
            source = ROOT / (module.replace('.', '/') + '.py')
            self.assertTrue(source.is_file(), path)
            tree = ast.parse(source.read_text())
            self.assertIn(function, {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}, path)


if __name__ == '__main__': unittest.main()
