import datetime as dt
import json
from pathlib import Path

from ipsol_comms.services import monthly_logic as logic

ROOT = Path(__file__).resolve().parents[1]


def test_months_cross_year():
    assert logic.months(dt.date(2025, 11, 20), dt.date(2026, 2, 3)) == ["2025-11", "2025-12", "2026-01", "2026-02"]


def test_assemble_profit_and_cash():
    rows = logic.assemble(["2026-01", "2026-02"], {
        "sales": {"2026-01": 1000, "2026-02": 500}, "cost_of_sales": {"2026-01": 700},
        "overheads": {"2026-01": 100, "2026-02": 600}, "money_in": {"2026-02": 900},
        "money_out": {"2026-01": 50}, "inquiries": {"2026-01": 4}})
    jan, feb = rows
    assert jan["month"] == "Jan 2026" and jan["gross_profit"] == 300 and jan["net_profit"] == 200
    assert feb["net_profit"] == -100 and feb["profit_to_date"] == 100
    assert jan["net_cash"] == -50 and feb["net_cash"] == 900 and jan["inquiries"] == 4 and feb["orders"] == 0


def test_report_is_registered():
    folder = ROOT / "ipsol_comms" / "report" / "monthly_progress"
    meta = json.loads((folder / "monthly_progress.json").read_text())
    assert meta["report_type"] == "Script Report" and meta["name"] == "Monthly Progress"
    assert (folder / "monthly_progress.py").exists() and (folder / "__init__.py").exists()
