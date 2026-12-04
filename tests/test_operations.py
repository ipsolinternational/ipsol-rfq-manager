"""Operations arithmetic and mocked service-boundary regressions.

The boundary tests are deliberately not represented as live ERPNext tests.
They exercise validation with permission/DB doubles and run without Bench.
"""
from datetime import date
from decimal import Decimal
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

from ipsol_rfq_manager.operations_domain import (
    delay_costs, intercompany_profit, normalize_reference, number, validate_quantities,
)


class OperationsMathTests(unittest.TestCase):
    def test_money_rejects_nonfinite_and_negative(self):
        for invalid in ("NaN", "Infinity", "-Infinity", -1, "bad"):
            with self.assertRaises(ValueError):
                number(invalid)
        self.assertEqual(number("100.125"), Decimal("100.125"))

    def test_zero_fx_is_rejected(self):
        with self.assertRaises(ValueError):
            intercompany_profit(100, 60, 5, 0, 10, 200)

    def test_separate_company_profit_does_not_double_count_transfer(self):
        result = intercompany_profit(100, 60, 5, "3.5", 30, 500)
        self.assertEqual(result["selling_estimated_profit"], 35)
        self.assertEqual(result["buying_transfer_total"], 350)
        self.assertEqual(result["buying_estimated_profit"], 120)

    def test_missing_customer_offer_is_not_zero_revenue_loss(self):
        result = intercompany_profit(100, 80, 5, 1, 10)
        self.assertIsNone(result["buying_estimated_profit"])

    def test_penalties_stop_on_actual_date_and_apply_cap(self):
        costs = delay_costs("2026-11-01", "2026-11-10", "2026-11-03", "2026-11-06",
                            20, 30, 100, "2026-12-04")
        self.assertEqual(costs, dict(delay_days=9, storage_days=3, penalty_estimate=100.0, demurrage_estimate=90.0))

    def test_future_deadline_has_no_penalty(self):
        costs = delay_costs("2026-12-10", None, "2026-12-12", None, 100, 100, 0, "2026-12-04")
        self.assertEqual(costs["penalty_estimate"], 0)
        self.assertEqual(costs["demurrage_estimate"], 0)

    def test_partial_acceptance_and_rejection_must_fit_shipment(self):
        self.assertEqual(validate_quantities(10, 8, 2), (Decimal(10), Decimal(8), Decimal(2)))
        with self.assertRaises(ValueError):
            validate_quantities(10, 9, 2)
        with self.assertRaises(ValueError):
            validate_quantities(0, 0, 0)

    def test_partial_reservation_cannot_exceed_remaining(self):
        validate_quantities(4, 0, 0, 4)
        with self.assertRaises(ValueError):
            validate_quantities(5, 0, 0, 4)

    def test_duplicate_reference_retains_punctuation(self):
        self.assertEqual(normalize_reference(" AbC / 12  "), "abc / 12")
        self.assertNotEqual(normalize_reference("RFQ-12"), normalize_reference("RFQ-123"))
        self.assertNotEqual(normalize_reference("A/2026/5"), normalize_reference("B/2026/5"))


class Doc:
    def __init__(self, **values):
        self.__dict__.update(values)

    def __getattr__(self, key):
        return None

    def get(self, key, default=None):
        return self.__dict__.get(key, default)

    def set(self, key, value):
        setattr(self, key, value)

    def check_permission(self, permission):
        if self.get("denied"):
            raise PermissionError(self.name)

    def get_doc_before_save(self):
        return self.get("before")


def load_service(filename, fake, common):
    path = Path(__file__).parents[1] / "ipsol_rfq_manager" / filename
    spec = importlib.util.spec_from_file_location("_test_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"frappe": fake, "frappe.utils": fake.utils,
                                "ipsol_rfq_manager.operations_common": common}):
        spec.loader.exec_module(module)
    return module


class ShipmentBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.fake = types.ModuleType("frappe")
        self.fake.whitelist = lambda *args, **kwargs: lambda fn: fn
        self.fake.throw = lambda msg: (_ for _ in ()).throw(ValueError(msg))
        self.fake.db = types.SimpleNamespace(get_value=Mock(side_effect=lambda dt, name, *a, **kw: name))
        self.fake.get_all = Mock(return_value=[])
        self.fake.get_list = Mock(return_value=[])
        self.fake.has_permission = Mock(return_value=True)
        self.fake.utils = types.ModuleType("frappe.utils")
        self.fake.utils.getdate = lambda value: date.fromisoformat(str(value)[:10])
        self.fake.utils.today = lambda: "2026-12-04"
        self.source_row = Doc(name="POI1", item_code="VALVE", stock_uom="Nos", stock_qty=10)
        self.po = Doc(doctype="Purchase Order", name="PO1", company="IPSOL", docstatus=1,
                      supplier="Vendor", items=[self.source_row])
        common = types.ModuleType("ipsol_rfq_manager.operations_common")
        common.check_company = Mock()
        common.check_user = Mock()
        common.company_query = Mock(return_value="1=1")
        common.readable = Mock(side_effect=lambda dt, name: self.po)
        common.opportunity_for = lambda doc: "OP1"
        self.module = load_service("execution.py", self.fake, common)
        self.doc = Doc(doctype="IPSOL Shipment", name="SHIP1", company="IPSOL", purchase_order="PO1", sales_order=None,
            status="Planned", currency="PKR", inspection_status="Pending", documents=[],
            items=[Doc(idx=1, purchase_order_item="POI1", sales_order_item=None, item_code="VALVE", stock_uom="Nos",
                       qty=6, received_qty=0, rejected_qty=0)])

    def test_valid_partial_plan_takes_source_row_lock(self):
        self.module.validate(self.doc)
        self.fake.db.get_value.assert_called_with("Purchase Order Item", "POI1", "name", for_update=True)
        self.assertEqual(self.doc.supplier, "Vendor")
        self.assertEqual(self.doc.opportunity, "OP1")

    def test_company_mismatch_is_rejected_before_reservation(self):
        self.po.company = "NIKEON"
        with self.assertRaisesRegex(ValueError, "company"):
            self.module.validate(self.doc)

    def test_active_shipments_reduce_order_balance(self):
        self.fake.get_all.side_effect = [[Doc(parent="SHIP2", qty=5)], ["SHIP2"]]
        with self.assertRaisesRegex(ValueError, "unallocated"):
            self.module.validate(self.doc)

    def test_cancelled_shipments_do_not_consume_balance(self):
        self.fake.get_all.side_effect = [[Doc(parent="SHIP2", qty=9)], []]
        self.module.validate(self.doc)

    def test_stock_uom_mismatch_rejected(self):
        self.doc.items[0].stock_uom = "Box"
        with self.assertRaisesRegex(ValueError, "stock UOM"):
            self.module.validate(self.doc)

    def test_duplicate_source_row_rejected(self):
        self.doc.items.append(Doc(**self.doc.items[0].__dict__))
        with self.assertRaisesRegex(ValueError, "twice"):
            self.module.validate(self.doc)

    def test_failed_inspection_blocks_shipment_release(self):
        self.doc.status = "In Transit"
        self.doc.inspection_status = "Failed"
        with self.assertRaisesRegex(ValueError, "inspection"):
            self.module.validate(self.doc)

    def test_delivery_requires_complete_accepted_rejected_allocation(self):
        self.doc.status = "Delivered"
        self.doc.inspection_status = "Waived"
        self.doc.inspection_notes = "Customer signed waiver"
        self.doc.actual_departure = "2026-12-01"
        self.doc.actual_delivery = "2026-12-04"
        self.doc.items[0].received_qty = 4
        with self.assertRaisesRegex(ValueError, "every delivered row"):
            self.module.validate(self.doc)
        self.doc.items[0].rejected_qty = 2
        self.module.validate(self.doc)

    def test_delivered_quantities_are_immutable(self):
        self.doc.status = "Delivered"
        self.doc.before = Doc(status="Delivered", company="IPSOL", purchase_order="PO1", sales_order=None,
                             actual_delivery="2026-12-04", items=[])
        self.doc.actual_delivery = "2026-12-04"
        with self.assertRaisesRegex(ValueError, "immutable"):
            self.module.validate(self.doc)

    def test_tracking_script_url_is_rejected(self):
        self.doc.tracking_url = "javascript:alert(1)"
        with self.assertRaisesRegex(ValueError, "https"):
            self.module.validate(self.doc)


class IntercompanyPermissionTests(unittest.TestCase):
    def setUp(self):
        self.fake = types.ModuleType("frappe")
        self.fake.whitelist = lambda *args, **kwargs: lambda fn: fn
        self.fake.throw = lambda msg: (_ for _ in ()).throw(ValueError(msg))
        self.fake.get_roles = Mock(return_value=["IPSOL Costing Manager"])
        self.fake.has_permission = Mock(return_value=True)
        self.fake.utils = types.ModuleType("frappe.utils")
        self.fake.utils.getdate = lambda value: date.fromisoformat(str(value)[:10])
        self.fake.utils.today = lambda: "2026-12-04"
        common = types.ModuleType("ipsol_rfq_manager.operations_common")
        common.check_company = Mock()
        common.company_query = Mock()
        common.readable = Mock()
        self.module = load_service("intercompany.py", self.fake, common)
        self.doc = Doc(selling_company="NIKEON", buying_company="IPSOL", source_quotation="Q1", customer_quotation="Q2")

    def test_sales_manager_does_not_get_confidential_costs_by_default(self):
        self.fake.get_roles.return_value = ["Sales Manager"]
        self.assertFalse(self.module.has_permission(self.doc))

    def test_both_companies_required(self):
        self.fake.has_permission.side_effect = lambda dt, mode, doc=None, user=None: doc != "NIKEON"
        self.assertFalse(self.module.has_permission(self.doc))

    def test_customer_quotation_permissions_required(self):
        self.fake.has_permission.side_effect = lambda dt, mode, doc=None, user=None: doc != "Q2"
        self.assertFalse(self.module.has_permission(self.doc))

    def test_success_returns_true_as_required_by_frappe_controller_hook(self):
        # Frappe applies native role permissions separately. Its controller-hook
        # chain treats None as a denial, so an allowed extra check returns True.
        self.assertIs(self.module.has_permission(self.doc), True)

    def test_empty_new_form_can_be_created_only_for_create_permission(self):
        self.assertTrue(self.module.has_permission(Doc(), ptype="create"))
        self.assertFalse(self.module.has_permission(Doc(), ptype="read"))


if __name__ == "__main__":
    unittest.main()
