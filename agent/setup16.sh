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
echo "rule: $(grep -c 'EXW OFFERS ONLY' CLAUDE.md prompts/eval.md prompts/orders.md | awk -F: '{s+=$2} END {print s}')"
echo SETUP16 OK
