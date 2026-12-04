import unittest
from ipsol_rfq_manager.intelligence_math import number, percentage, price_trends, supplier_score
from ipsol_rfq_manager.reporting import spreadsheet_value, table_html


class PriceAnalysisTests(unittest.TestCase):
    def row(self, rate=100, **kwargs):
        data = dict(company="IPSOL", item_code="VALVE", stock_uom="Nos", base_currency="PKR",
                    source_type="Supplier Quotation", base_stock_rate=rate,
                    transaction_date="2026-01-01", name="SQ-1", item_row="ROW-1", supplier="Vendor")
        data.update(kwargs)
        return data

    def test_reports_large_change_against_prior_median(self):
        result = price_trends([self.row(100), self.row(110, name="SQ-2"), self.row(180, transaction_date="2026-02-01")])
        self.assertEqual(result[0]["previous_median"], 105)
        self.assertEqual(result[0]["deviation_percent"], 71.43)
        self.assertTrue(result[0]["clarification_required"])

    def test_never_mixes_company_unit_currency_or_quote_and_purchase(self):
        rows = [self.row(), self.row(5, company="NIKEON"), self.row(8, stock_uom="Box"),
                self.row(12, base_currency="USD"), self.row(25, source_type="Purchase Order")]
        result = price_trends(rows)
        self.assertEqual(len(result), 5)
        self.assertTrue(all(r["previous_median"] is None for r in result))

    def test_single_record_is_not_an_outlier(self):
        result = price_trends([self.row(99999)])
        self.assertIsNone(result[0]["deviation_percent"])
        self.assertFalse(result[0]["clarification_required"])

    def test_invalid_rates_are_not_comparable(self):
        rows = [self.row(float("nan")), self.row(float("inf")), self.row(-100), self.row(0), self.row(100, stock_uom=None)]
        self.assertEqual(price_trends(rows), [])
        self.assertIsNone(number("NaN"))
        self.assertIsNone(percentage(0, 0))

    def test_missing_supplier_evidence_is_not_success(self):
        score = supplier_score({"management_score": 80, "response_rate": None})
        self.assertEqual(score["score"], 80)
        self.assertEqual(score["evidence_coverage_percent"], 15)
        self.assertEqual(score["dimensions"], ["management_score"])
        self.assertIsNone(supplier_score({})["score"])

    def test_score_weights_and_bounds(self):
        score = supplier_score({"response_rate": 100, "technical_acceptance": 100,
                                "on_time_delivery": 0, "quality_acceptance": 100, "management_score": 100})
        self.assertEqual(score["score"], 75)
        self.assertEqual(score["evidence_coverage_percent"], 100)


class SafeExportTests(unittest.TestCase):
    def test_untrusted_spreadsheet_formulas_are_text(self):
        for value in ("=HYPERLINK(\"bad\")", "+1+1", "-cmd", "@SUM(A1)", "\t=cmd"):
            self.assertEqual(spreadsheet_value(value), "'" + value)
        self.assertEqual(spreadsheet_value(-2), -2)
        self.assertEqual(spreadsheet_value("Valve 2"), "Valve 2")

    def test_pdf_escapes_external_content(self):
        result = table_html("<script>alert(1)</script>", [("x", "<Heading>")], [{"x": '<img src=x onerror="x">'}])
        self.assertNotIn("<script>", result)
        self.assertNotIn("<img ", result)
        self.assertIn("&lt;Heading&gt;", result)


if __name__ == "__main__":
    unittest.main()
