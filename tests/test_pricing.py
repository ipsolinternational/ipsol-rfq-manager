import unittest
from decimal import Decimal

from ipsol_rfq_manager.pricing import allocate, allocation_weights, cost_rows, number, remaining_stock, target_price


def row(key='a', supplier='A', qty=10, rate=10, **extra):
    return dict(item_row=key, supplier=supplier, qty=qty, converted_rate=rate, **extra)


class PricingTests(unittest.TestCase):
    def test_markup_is_cost_based(self):
        result = cost_rows([row()], percentage=20)
        self.assertEqual(result['rows'][0]['selling_rate'], Decimal(12))
        self.assertEqual(result['totals']['profit_amount'], Decimal(20))

    def test_margin_is_sales_based(self):
        result = cost_rows([row()], profit_method='margin', percentage=20)
        self.assertEqual(result['rows'][0]['selling_rate'], Decimal('12.5'))
        self.assertEqual(result['totals']['margin_pct'], Decimal(20))

    def test_commission_and_discount_preserve_margin(self):
        result = cost_rows([row()], profit_method='margin', percentage=20, commission_pct=10, discount_pct=10)
        self.assertAlmostEqual(float(result['totals']['margin_pct']), 20)
        self.assertAlmostEqual(float(result['totals']['net_selling_amount']), 100 / .7)
        self.assertAlmostEqual(float(result['rows'][0]['selling_rate']) * .9 * 10, 100 / .7)

    def test_one_hundred_markup_allowed_one_hundred_margin_rejected(self):
        self.assertEqual(cost_rows([row()], percentage=100)['rows'][0]['selling_rate'], Decimal(20))
        with self.assertRaises(ValueError): cost_rows([row()], percentage=100, profit_method='margin')

    def test_margin_plus_commission_cannot_reach_one_hundred(self):
        with self.assertRaises(ValueError): cost_rows([row()], percentage=90, profit_method='margin', commission_pct=10)

    def test_supplier_expenses_do_not_cross_allocate(self):
        result = cost_rows([row(), row('b','B')], [{'category':'freight','amount':20,'supplier':'A'}])
        self.assertEqual([r['allocated_expenses'] for r in result['rows']], [Decimal(20), Decimal(0)])
    def test_source_comparison_landed_expense_carries_into_costing(self):
        result=cost_rows([row(source_landed_expense=15)])
        self.assertEqual(result['totals']['landed_amount'],Decimal(115))

    def test_unknown_expense_supplier_rejected(self):
        with self.assertRaises(ValueError): cost_rows([row()], [{'amount':20,'supplier':'C'}])

    def test_recoverable_tax_is_cash_not_landed_cost(self):
        result = cost_rows([row()], [{'category':'recoverable_tax','amount':20,'recoverable':True}])
        self.assertEqual(result['totals']['landed_amount'], Decimal(100))
        self.assertEqual(result['totals']['cash_requirement'], Decimal(120))

    def test_user_duty_and_risk_included(self):
        result = cost_rows([row(duty_pct=10)], risk_pct=10)
        self.assertEqual(result['totals']['duty_amount'], Decimal(10))
        self.assertEqual(result['totals']['risk_amount'], Decimal(11))
        self.assertEqual(result['totals']['landed_amount'], Decimal(121))

    def test_value_allocation(self):
        result = cost_rows([row(qty=1,rate=10),row('b',qty=1,rate=30)], [{'amount':40}])
        self.assertEqual([r['allocated_expenses'] for r in result['rows']], [Decimal(10),Decimal(30)])

    def test_quantity_allocation(self):
        result = cost_rows([row(qty=1,rate=10),row('b',qty=3,rate=30)], [{'amount':40}], basis='quantity')
        self.assertEqual([r['allocated_expenses'] for r in result['rows']], [Decimal(10),Decimal(30)])

    def test_weight_allocation(self):
        result = cost_rows([row(qty=1,weight_per_unit=3),row('b',qty=1,weight_per_unit=1)], [{'amount':40}], basis='weight')
        self.assertEqual([r['allocated_expenses'] for r in result['rows']], [Decimal(30),Decimal(10)])

    def test_volume_allocation(self):
        self.assertEqual(allocation_weights([row(volume_per_unit=2)], 'volume'), [Decimal(20)])

    def test_missing_weight_is_not_silently_value_allocated(self):
        with self.assertRaises(ValueError): cost_rows([row()], [{'amount':10}], basis='weight')

    def test_allocation_residual_conserved(self):
        pieces = allocate('0.01',[Decimal(1)]*3)
        self.assertEqual(sum(pieces),Decimal('0.01'))

    def test_override_changes_only_selected_line(self):
        result=cost_rows([row(),row('b')], percentage=10, overrides={'b':30})
        self.assertEqual([r['selling_rate'] for r in result['rows']],[Decimal(11),Decimal(13)])

    def test_reject_nonfinite_and_malformed_numeric(self):
        for value in ('NaN','Infinity','-Infinity','1foo'):
            with self.subTest(value=value), self.assertRaises(ValueError): number(value)

    def test_reject_zero_quantity_and_rate(self):
        for bad in (row(qty=0),row(rate=0)):
            with self.assertRaises(ValueError):cost_rows([bad])

    def test_reject_negative_expense(self):
        with self.assertRaises(ValueError): cost_rows([row()],[{'amount':-1}])

    def test_reverse_margin_matches_forward(self):
        result=target_price(100,20,'margin',10)
        self.assertAlmostEqual(result['maximum_landed_cost'],70)
        forward=cost_rows([row(qty=1,rate=70)],profit_method='margin',percentage=20,commission_pct=10)
        self.assertEqual(forward['rows'][0]['selling_rate'],Decimal(100))

    def test_reverse_markup_matches_forward(self):
        result=target_price(132,20,'markup',0)
        self.assertAlmostEqual(result['maximum_landed_cost'],110)

    def test_partial_reservation_uses_stock_uom(self):
        self.assertEqual(remaining_stock(10,12,60),Decimal(5))

    def test_multiple_partial_orders_fit(self):
        first=remaining_stock(10,12,0,3)
        second=remaining_stock(10,12,first*12,4)
        self.assertEqual(remaining_stock(10,12,(first+second)*12),Decimal(3))

    def test_overreservation_rejected(self):
        with self.assertRaises(ValueError): remaining_stock(10,12,100,2)

    def test_cancelled_reservation_releases_quantity(self):
        self.assertEqual(remaining_stock(10,12,36),Decimal(7))
        self.assertEqual(remaining_stock(10,12,0),Decimal(10))

    def test_negative_or_nan_factor_rejected(self):
        for factor in (0,-1,'NaN'):
            with self.assertRaises(ValueError): remaining_stock(10,factor,0)


if __name__ == '__main__': unittest.main()
