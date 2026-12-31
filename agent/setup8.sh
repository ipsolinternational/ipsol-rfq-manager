#!/bin/bash
# 1-Jan-2027 (Ahmad): customer requirements change every time -> the origin is asked on EVERY case,
# never taken from saved rules or earlier cases. Also makes sure the origin gate from setup7 is in.
# Run as claudebot:  bash ~/ipsol-agent/setup8.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
[ -f setup7.sh ] && bash setup7.sh >/dev/null
sed -i "s/   - Not stated -> check the learned rules first (e.g. a rule for this customer). Still unknown -> /   - Not stated -> /" prompts/intake.md
sed -i "s/ from the customer, Ahmad or a learned rule (not 'not stated')/ from the customer or Ahmad for THIS case (not 'not stated')/" prompts/intake.md
sed -i "s/ given by the customer, by Ahmad, or by a learned rule (Agent Question rule)\./ given by the customer or by Ahmad for THIS case./" prompts/rfq.md
grep -q "ORIGIN EVERY CASE" CLAUDE.md || cat >> CLAUDE.md <<'EOF'

## ORIGIN EVERY CASE (Ahmad, 1-Jan-2027)
Customer requirements change from inquiry to inquiry: the supplier countries / origin are decided per case only, from the customer's documents or the answer of the customer or Ahmad for that case. Never take the origin from learned rules, earlier cases or the customer's history, and never write a learned rule about origin.
EOF
grep -q "NO SUBMIT WITHOUT ORIGIN" CLAUDE.md || cat >> CLAUDE.md <<'EOF'
- NO SUBMIT WITHOUT ORIGIN: never submit (send) any RFQ, draft or approved, while its case has no 'CLAUDE-ORIGIN: <countries>' from the customer or Ahmad for that case. A draft RFQ made before the origin was known is kept on hold (comment CLAUDE-HOLD); once the origin is confirmed, remove from it every supplier not located in the confirmed countries, add suppliers from those countries if needed, and raise a new Approval question before submitting.
EOF
echo "gate: $(grep -c 'ORIGIN GATE' prompts/rfq.md)  learned-rule refs left: $(grep -c 'learned rule' prompts/rfq.md prompts/intake.md | awk -F: '{s+=$2} END {print s}')  every-case: $(grep -c 'ORIGIN EVERY CASE' CLAUDE.md)  no-submit: $(grep -c 'NO SUBMIT WITHOUT ORIGIN' CLAUDE.md)"
echo SETUP8 OK
