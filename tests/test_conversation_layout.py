"""Conversation-tab placement against Frappe's pinned field-order algorithm."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

from ipsol_rfq_manager.conversation_policy import CUSTOMER_TYPES, DOCUMENT_TYPES


ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = json.loads((ROOT / "tests/fixtures/v16_contracts.json").read_text())["doctypes"]
LAYOUTS = json.loads((ROOT / "tests/fixtures/v16_conversation_layout.json").read_text())["doctypes"]
spec = importlib.util.spec_from_file_location("pinned_frappe_layout", ROOT / "tests/fixtures/frappe_v16_field_layout.py")
upstream = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upstream)


class Row(dict):
    def __getattr__(self, name):
        return self.get(name)

    def __setattr__(self, name, value):
        self[name] = value


class MetadataSite:
    def __init__(self):
        self.native = {dt: [Row({"hidden": 0, **field}) for field in LAYOUTS.get(dt, [
            {"fieldname": name, **value} for name, value in CONTRACTS[dt].items()
        ])] for dt in DOCUMENT_TYPES}
        self.custom = {dt: {} for dt in DOCUMENT_TYPES}
        self.setters = {}
        self.writes = []

    def add(self, doctype, **field):
        self.custom[doctype][field["fieldname"]] = Row({"name": doctype + "-" + field["fieldname"],
            "dt": doctype, "hidden": 0, "is_custom_field": True, **field})

    def get_meta(self, doctype):
        meta = upstream.PinnedMeta()
        meta.fields = deepcopy(self.native[doctype]) + deepcopy(list(self.custom[doctype].values()))
        meta._fields = {field.fieldname: field for field in meta.fields}
        if doctype in self.setters:
            meta.field_order = self.setters[doctype]["value"]
        meta.sort_fields()
        return meta

    def get_all(self, doctype, filters, fields):
        if doctype == "Custom Field":
            return list(self.custom[filters["dt"]].values())
        if doctype == "Property Setter":
            return [self.setters[filters["doc_type"]]] if filters["doc_type"] in self.setters else []
        raise AssertionError(doctype)

    def create_fields(self, fields, update=True):
        for doctype, rows in fields.items():
            for row in rows:
                existing = self.custom[doctype].get(row["fieldname"])
                if existing and not update:
                    continue
                merged = {**(existing or {}), **row}
                if existing != merged:
                    self.writes.append((doctype, deepcopy(row)))
                    self.add(doctype, **{key: value for key, value in merged.items() if key != "doctype"})

    def set_value(self, doctype, name, fieldname, value, **kwargs):
        assert doctype == "Property Setter"
        setter = next(row for row in self.setters.values() if row.name == name)
        self.writes.append((name, fieldname, value))
        setter[fieldname] = value


def load_layout(site):
    frappe = types.ModuleType("frappe")
    frappe.get_meta = site.get_meta
    frappe.get_all = site.get_all
    frappe.db = types.SimpleNamespace(set_value=site.set_value)
    frappe.clear_cache = lambda **kwargs: None
    modules = {"frappe": frappe}
    for name in ("frappe.custom", "frappe.custom.doctype", "frappe.custom.doctype.custom_field",
                 "frappe.custom.doctype.custom_field.custom_field"):
        modules[name] = types.ModuleType(name)
    modules["frappe.custom.doctype.custom_field.custom_field"].create_custom_fields = site.create_fields
    spec = importlib.util.spec_from_file_location("conversation_layout_under_test", ROOT / "ipsol_rfq_manager/conversation_layout.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


class ConversationLayoutTests(unittest.TestCase):
    def setUp(self):
        self.site = MetadataSite()
        self.layout = load_layout(self.site)

    def old_panel(self, doctype):
        self.site.add(doctype, fieldname="ipsol_conversation_tab", fieldtype="Tab Break", label="Supplier Conversation")
        self.site.add(doctype, fieldname="ipsol_conversation", fieldtype="HTML", insert_after="ipsol_conversation_tab")

    def assert_dedicated(self, doctype):
        meta = self.site.get_meta(doctype)
        names = [field.fieldname for field in meta.fields]
        self.assertEqual(names[-3:], list(self.layout.PANEL_FIELDS))
        self.assertEqual(meta.fields[-3].fieldtype, "Tab Break")
        self.assertEqual(meta.fields[-2].fieldtype, "Section Break")
        self.assertEqual(meta.fields[-1].fieldtype, "HTML")
        # Frappe inserts its standard Details tab when the first visible field
        # is not a Tab Break. The old panel was incorrectly that first field.
        self.assertNotEqual(next(field for field in meta.fields if not field.hidden).fieldtype, "Tab Break")
        return meta

    def test_old_rfq_tab_reproduces_replaced_details_then_repairs_native_columns(self):
        dt = "Request for Quotation"
        self.old_panel(dt)
        before = self.site.get_meta(dt)
        self.assertEqual(before.fields[0].fieldname, "ipsol_conversation_tab")
        self.assertLess([f.fieldname for f in before.fields].index("ipsol_conversation"),
                        [f.fieldname for f in before.fields].index("column_break1"))
        self.layout.ensure_conversation_layout()
        after = self.assert_dedicated(dt)
        self.assertEqual([dict(field) for field in after.fields[:-3]],
                         [{**field, "idx": index} for index, field in enumerate(self.site.native[dt], 1)])
        self.assertEqual(after.fields[-3].label, "Supplier Conversations")

    def test_customer_legacy_tab_and_business_fields_keep_their_relative_order(self):
        dt = "Opportunity"
        self.old_panel(dt)
        self.site.add(dt, fieldname="custom_customer_conversation", fieldtype="Tab Break", label="Customer Conversation", insert_after="party_name")
        self.site.add(dt, fieldname="custom_customer_email_threads", fieldtype="HTML", insert_after="custom_customer_conversation")
        self.site.add(dt, fieldname="custom_customer_rfq_number", fieldtype="Data", label="Customer RFQ Number", insert_after="ipsol_conversation_tab", reqd=1)
        self.site.add(dt, fieldname="custom_unread_emails", fieldtype="Int", insert_after="ipsol_conversation")
        self.site.add(dt, fieldname="custom_case_owner", fieldtype="Link", options="User", insert_after="custom_customer_rfq_number")
        ordinary = [f.fieldname for f in self.site.get_meta(dt).fields if f.fieldname not in self.layout.PANEL_FIELDS]
        self.layout.ensure_conversation_layout()
        after = self.assert_dedicated(dt)
        self.assertEqual([field.fieldname for field in after.fields[:-3]], ordinary)
        self.assertEqual(self.site.custom[dt]["custom_customer_conversation"].label, "Customer Conversation")
        self.assertEqual(self.site.custom[dt]["custom_customer_rfq_number"].reqd, 1)
        self.assertEqual(self.site.custom[dt]["custom_case_owner"].options, "User")

    def test_supplier_legacy_html_and_tab_are_preserved(self):
        dt = "Request for Quotation"
        self.old_panel(dt)
        self.site.add(dt, fieldname="custom_supplier_conversations", fieldtype="Tab Break", label="Supplier Conversations", insert_after="terms")
        self.site.add(dt, fieldname="custom_supplier_email_threads", fieldtype="HTML", insert_after="custom_supplier_conversations")
        old = deepcopy(self.site.custom[dt]["custom_supplier_email_threads"])
        self.layout.ensure_conversation_layout()
        self.assert_dedicated(dt)
        self.assertEqual(self.site.custom[dt]["custom_supplier_email_threads"], old)

    def test_customize_form_order_override_relocates_only_panel_controls(self):
        dt = "Opportunity"
        self.old_panel(dt)
        original = [f.fieldname for f in self.site.get_meta(dt).fields]
        original.remove("status")
        original.insert(original.index("party_name") + 1, "status")
        self.site.setters[dt] = Row(name="Opportunity-main-field_order", value=json.dumps(original))
        self.layout.ensure_conversation_layout()
        after = self.assert_dedicated(dt)
        self.assertEqual([field.fieldname for field in after.fields[:-3]],
                         [name for name in original if name not in self.layout.PANEL_FIELDS])

    def test_existing_setter_without_panel_names_is_not_rewritten(self):
        dt = "Opportunity"
        order = [field.fieldname for field in self.site.native[dt]]
        self.site.setters[dt] = Row(name="Opportunity-main-field_order", value=json.dumps(order))
        old = deepcopy(self.site.setters[dt])
        self.layout.ensure_conversation_layout()
        self.assert_dedicated(dt)
        self.assertEqual(self.site.setters[dt], old)

    def test_repair_is_idempotent_for_all_eleven_documents(self):
        for doctype in DOCUMENT_TYPES:
            self.old_panel(doctype)
        self.layout.ensure_conversation_layout()
        first = deepcopy(self.site.custom)
        self.site.writes.clear()
        self.layout.ensure_conversation_layout()
        self.assertEqual(self.site.custom, first)
        self.assertEqual(self.site.writes, [])
        for doctype in DOCUMENT_TYPES:
            meta = self.assert_dedicated(doctype)
            expected = "Customer Conversation" if doctype in CUSTOMER_TYPES else "Supplier Conversation"
            if doctype == "Request for Quotation":
                expected = "Supplier Conversations"
            self.assertEqual(meta.fields[-3].label, expected)

    def test_counter_and_price_review_fields_remain_outside_panel(self):
        dt = "Supplier Quotation"
        self.old_panel(dt)
        self.site.add(dt, fieldname="custom_unread_emails", fieldtype="Int", insert_after="ipsol_conversation")
        self.site.add(dt, fieldname="ipsol_prices_reviewed", fieldtype="Check", insert_after="ipsol_conversation_tab")
        self.layout.ensure_conversation_layout()
        meta = self.assert_dedicated(dt)
        names = [field.fieldname for field in meta.fields]
        self.assertLess(names.index("ipsol_prices_reviewed"), names.index("ipsol_conversation_tab"))
        self.assertLess(names.index("custom_unread_emails"), names.index("ipsol_conversation_tab"))

    def test_same_named_business_data_field_is_not_overwritten(self):
        dt = "Lead"
        self.site.add(dt, fieldname="ipsol_conversation", fieldtype="Data", label="Existing Business Reference", insert_after="lead_name")
        before = deepcopy(self.site.custom[dt])
        self.layout.ensure_conversation_layout()
        self.assertEqual(self.site.custom[dt], before)

    def test_new_data_fields_anchor_inside_details_not_last_native_tab(self):
        for dt in ("Opportunity", "Request for Quotation"):
            fields = self.site.get_meta(dt).fields
            anchor = self.layout.details_anchor(fields)
            names = [field.fieldname for field in fields]
            first_tab = next(index for index, field in enumerate(fields) if field.fieldtype == "Tab Break")
            self.assertEqual(names.index(anchor), first_tab - 1)


if __name__ == "__main__":
    unittest.main()
