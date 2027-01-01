#!/bin/bash
# 1-Jan-2027 (Ahmad): one origin country per case where possible - avoid splitting a small order across China / Japan / Italy.
# Run as claudebot:  bash ~/ipsol-agent/setup17.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
python3 - <<'PY2'
import re
p = "CLAUDE.md"; s = open(p).read()
s = re.sub(r"\n## ONE ORIGIN PER CASE .*?(?=\n## |\Z)", "", s, flags=re.S)
open(p, "w").write(s)
PY2
grep -q "ONE ORIGIN PER CASE" CLAUDE.md || cat >> CLAUDE.md <<'EOF'

## ONE ORIGIN PER CASE - TWO QUOTATIONS (Ahmad, 1-Jan-2027; every costing; overrides 'cheapest per line' and the 'second cheapest draft' rule)
Make TWO draft quotations for every case (each with its own Costing Sheet revision, 20 % margin, EXW):
- QUOTATION 1 - SAME COUNTRY (the recommended one): choose ONE main origin country = the country whose acceptable offers from TRUSTED suppliers cover the most items by value (price as tie-breaker). Every item from suppliers in that country (cheapest acceptable trusted offer per item within it; fewer suppliers is better). Items the main country did not quote or quoted Not Acceptable: FIRST a MISSING ITEMS WAVE to more suppliers in the SAME country; only if it brings nothing by the internal due date, take that item from another country (prefer one already used) and say why.
- QUOTATION 2 - BEST PRICE OVERALL: the cheapest technically acceptable offer per item from ANY country / supplier (no outliers, no 'Reject' suppliers; unverified suppliers allowed but marked). State the countries and the number of separate shipments it needs.
- If both come out the same (the cheapest offers are all in one country), make only Quotation 1 and say so.
- A customer's brand rule comes first (OEM / authorised distributor wherever they are); a customer's origin rule limits the countries for both quotations.
- ONE Approval question for both: for each quotation - total, cost, margin, suppliers with their reliability rating, value per country, number of shipments, lead time, missing items; and the difference between the two. Ahmad submits the one he wants to send (or both as Option 1 / Option 2).
EOF
grep -q "ONE ORIGIN PER CASE" prompts/eval.md || echo "
ONE ORIGIN PER CASE - TWO QUOTATIONS (CLAUDE.md) applies to the supplier selection above: Quotation 1 same country, Quotation 2 best price overall." >> prompts/eval.md
grep -q "ONE ORIGIN PER CASE" run-quotes.sh || sed -i "s|^8b. Apply OFFER HANDLING FLOW|8a. Apply ONE ORIGIN PER CASE - TWO QUOTATIONS (CLAUDE.md) in steps 4-6: Quotation 1 same country, Quotation 2 best price overall, one Approval question for both.\n8b. Apply OFFER HANDLING FLOW|" run-quotes.sh
echo "rule: $(grep -c 'ONE ORIGIN PER CASE' CLAUDE.md prompts/eval.md run-quotes.sh | awk -F: '{s+=$2} END {print s}')"
echo SETUP17 OK
