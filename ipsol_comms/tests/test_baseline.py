import ast
import csv
from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_existing_fieldnames_have_exact_types_in_owner_baseline():
    baseline = ROOT / "docs" / "Existing_ERPNext_Custom_Fields_Baseline.csv"
    rows = {row["ID"]: row["Field Type"] for row in csv.DictReader(baseline.open(encoding="utf-8-sig"))}
    tree = ast.parse((ROOT / "ipsol_comms" / "setup.py").read_text())
    source = next(x.value for x in tree.body if isinstance(x, ast.Assign)
                  and any(isinstance(t, ast.Name) and t.id == "FIELD_SPECS" for t in x.targets))
    specs = ast.literal_eval(source)
    reuse = []
    missing = []
    for doctype, items in specs.items():
        for name, label, field_type, options, after in items:
            key = doctype + "-" + name
            if key in rows:
                reuse.append(key)
                assert rows[key] == field_type, (key, rows[key], field_type)
            else:
                missing.append(key)
    assert "Opportunity-custom_customer_rfq_number" in reuse
    assert "Request for Quotation-custom_supplier_email_threads" in reuse
    assert "Supplier-custom_ipsol_additional_groups" in missing
    assert "Request for Quotation-custom_ipsol_cst_due" in missing
    assert len(rows) == 257
