#!/bin/bash
# 1-Jan-2027 (Ahmad): standard sea freight for costings.
# Run as claudebot:  bash ~/ipsol-agent/setup14.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
grep -q "FREIGHT RATE RULE" CLAUDE.md || cat >> CLAUDE.md <<'EOF'

## FREIGHT RATE RULE (Ahmad, 1-Jan-2027)
- Sea freight China -> Karachi: USD 6,000 per 40 ft FCL (Ahmad's forwarder account). Use it in every CFR/CIF costing from China instead of an estimate. Work out the containers from weight and volume (a 40 ft takes about 26 t or 67 m3; long pipe lengths need a 40 ft); part loads below about 10 m3 / 8 t: LCL, ask Ahmad for the rate.
- Plus USD 500 documentation lumpsum per shipment (documentation_cost).
- Other origins (Europe, USA, Japan, Korea, Turkey): no standard rate yet - ask Ahmad with an Agent Question and use a clearly marked estimate meanwhile.
EOF
echo "rule: $(grep -c 'FREIGHT RATE RULE' CLAUDE.md)"
echo SETUP14 OK
