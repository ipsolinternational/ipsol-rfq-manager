import ast
import pathlib
import re
from datetime import datetime

SRC = pathlib.Path(__file__).resolve().parents[1] / "services" / "fx_rates.py"


def _load():
    tree = ast.parse(SRC.read_text())
    keep = [n for n in tree.body if isinstance(n, ast.Assign) or
            (isinstance(n, ast.FunctionDef) and n.name == "parse_rates")]
    ns = {"re": re, "datetime": datetime}
    exec(compile(ast.Module(body=keep, type_ignores=[]), str(SRC), "exec"), ns)
    return ns["parse_rates"]


HTML = """
<p class="font-r text-navy-custom fs-6">
    Last updated:

Thursday 24 December 2026 06:05:16 PM                </p>
<tr><td class="x"></td><td class="font-r">US Dollar</td>
<td class="font-r fs-small text-navy-custom value">3.6725</td></tr>
<tr><td class="x"></td><td class="font-r">Chinese Yuan - Offshore</td>
<td class="font-r value">0.549611</td></tr>
<tr><td></td><td class="font-r">Euro</td>
<td class="font-r fs-small text-navy-custom value">3.929909</td></tr>
<tr><td></td><td>Pakistan Rupee</td><td class="value">0.013277</td></tr>
"""


def test_parse_cbuae_rates():
    day, rates = _load()(HTML)
    assert str(day) == "2026-12-24"
    assert rates == {"USD": 3.6725, "EUR": 3.929909}


def test_parse_empty_page():
    assert _load()("") == (None, {})
