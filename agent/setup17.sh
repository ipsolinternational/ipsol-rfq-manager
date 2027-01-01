#!/bin/bash
# 1-Jan-2027 (Ahmad): one origin country per case where possible - avoid splitting a small order across China / Japan / Italy.
# Run as claudebot:  bash ~/ipsol-agent/setup17.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
grep -q "ONE ORIGIN PER CASE" CLAUDE.md || cat >> CLAUDE.md <<'EOF'

## ONE ORIGIN PER CASE (Ahmad, 1-Jan-2027; every costing / supplier selection - applies before 'cheapest per line')
- Choose ONE main origin country for the whole case: the country whose acceptable, trusted offers cover the most items (by value), price as the tie-breaker. Select all items from suppliers in that country (cheapest acceptable trusted offer per item within that country; fewer suppliers is better).
- Items that the main country did not quote, or quoted Not Acceptable: FIRST raise a MISSING ITEMS WAVE to more suppliers IN THE SAME COUNTRY (ERPNext + finder database). Only if that wave brings no acceptable offer by the internal due date, use an offer from another country - and prefer a country already used on the case.
- Never split items across countries just to save a little: a line from another country is allowed only when the main country has no acceptable offer for it, or the saving on the whole case is more than 15 % after adding a separate shipment / consolidation cost.
- A customer's brand rule still comes first (OEM / authorised distributor wherever they are); a customer's origin rule limits the countries.
- The approval question states: main origin country, items and value per country, and why any item comes from another country.
EOF
grep -q "ONE ORIGIN PER CASE" prompts/eval.md || echo "
ONE ORIGIN PER CASE (CLAUDE.md) applies to the supplier selection above: one main country, missing items re-sourced in the same country first." >> prompts/eval.md
grep -q "ONE ORIGIN PER CASE" run-quotes.sh || sed -i "s|^8b. Apply OFFER HANDLING FLOW|8a. Apply ONE ORIGIN PER CASE (CLAUDE.md) in step 4: one main country, missing items re-sourced in that country first.\n8b. Apply OFFER HANDLING FLOW|" run-quotes.sh
echo "rule: $(grep -c 'ONE ORIGIN PER CASE' CLAUDE.md prompts/eval.md run-quotes.sh | awk -F: '{s+=$2} END {print s}')"
echo SETUP17 OK
