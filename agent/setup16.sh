#!/bin/bash
# 1-Jan-2027 (Ahmad): every customer quotation is EX WORKS - no freight, no lumpsum at offer stage.
# Freight is added only at the customer PO stage with the actual forwarder rate.
# Run as claudebot:  bash ~/ipsol-agent/setup16.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
grep -q "EXW OFFERS ONLY" CLAUDE.md || cat >> CLAUDE.md <<'EOF'

## EXW OFFERS ONLY (Ahmad, 1-Jan-2027; overrides every earlier CFR/CIF/FOB, freight-estimate and USD 500 lumpsum rule for quotations)
- Every customer quotation and costing is on EX WORKS basis for ALL customers, whatever incoterm the customer asked for: Costing Sheet incoterm EXW, named_place empty, freight_cost 0, documentation_cost 0, insurance_cost 0, charge_freight_separately 0. Never estimate freight at the offer stage.
- The quotation and the offer email say: 'Prices are Ex Works (EXW) <supplier country>. Freight and delivery to destination will be quoted at the time of order.'
- At the customer PO stage (orders job) the actual freight is worked out: China -> Karachi USD 6,000 per 40 ft FCL (FREIGHT RATE RULE), other origins or LCL: ask Ahmad / the forwarder for the rate; the freight then goes on the Sales Order / proforma as a separate line for Ahmad's approval.
EOF
grep -q "EXW OFFERS ONLY" prompts/eval.md || echo "
EXW OFFERS ONLY (CLAUDE.md) overrides FREIGHT AND OFFER above: EXW quotations, no freight, no lumpsum." >> prompts/eval.md
grep -q "EXW OFFERS ONLY" prompts/orders.md || echo "
EXW OFFERS ONLY (CLAUDE.md): when a customer PO arrives, work out the actual freight (FREIGHT RATE RULE) and add it to the draft Sales Order as a separate line, listed in the Approval question." >> prompts/orders.md
grep -q "MISSING ITEMS WAVE" CLAUDE.md || cat >> CLAUDE.md <<'EOF'

## MISSING ITEMS WAVE (Ahmad, 1-Jan-2027; eval job, quotes batch, run-case)
- When the evaluation finds items with NO acceptable offer (not quoted, regretted, Not Acceptable, or open clarification that cannot close in time), do not stop at a partial offer:
  1. Raise an RFQ wave AT ONCE for those items only: a new Request for Quotation on the same case with only the missing items, invited to (a) new suppliers for those product groups (ERPNext + finder database, foreign, trusted first, same country / brand rule as the case) and (b) suppliers who quoted other items but skipped these. Submit it (RFQs are automatic). schedule_date = as soon as practical (at least 2 working days; before the internal due date where possible). Comment on the case 'CLAUDE-MISSING-WAVE <rfq> <n items> <n suppliers>'.
  2. Still make the draft quotation with the items that have acceptable offers, marked in the approval question 'PARTIAL: <n> items awaiting prices (RFQ <rfq>)', so Ahmad can decide to send a partial offer or wait.
  3. When the wave offers arrive, evaluate them (OFFER HANDLING FLOW) and update the costing + draft quotation (or make a new revision if the first one was already submitted), and raise one Approval question 'Updated quotation <name>: missing items now priced'.
- Never raise a second wave for the same items within 3 days; if the wave brings nothing, ask Ahmad whether to drop the items or ask the customer for an extension.
EOF
echo "wave: $(grep -c "MISSING ITEMS WAVE" CLAUDE.md)"
echo "rule: $(grep -c 'EXW OFFERS ONLY' CLAUDE.md prompts/eval.md prompts/orders.md | awk -F: '{s+=$2} END {print s}')"
echo SETUP16 OK
