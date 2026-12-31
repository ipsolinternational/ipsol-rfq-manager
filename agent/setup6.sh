#!/bin/bash
# 1-Jan-2027 (Ahmad): every inquiry is a NIKEON case; RFQs go to foreign suppliers only.
# Run as claudebot:  bash ~/ipsol-agent/setup6.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
grep -q "ALL INQUIRIES = NIKEON" CLAUDE.md || cat >> CLAUDE.md <<'EOF'

## ALL INQUIRIES = NIKEON, FOREIGN SUPPLIERS ONLY (Ahmad, 1-Jan-2027; overrides older company/supplier rules)
- Every customer inquiry is a NIKEON case: company NIKEON GENERAL TRADING - FZCO, currency USD, conversion_rate 3.6725, item codes NGT-<case 4 digits>-NN, whichever mailbox the customer wrote to. Never create IPSOL cases.
- RFQs go from proc@ngt-fzco.ae with the 'NIKEON - Supplier RFQ' template and NIKEON letter head.
- Suppliers: FOREIGN manufacturers and established exporters only (China, Europe, USA, Japan, Korea, Turkey, UAE stockists of foreign makes, etc., following the case's origin rule). NO Pakistani suppliers (country Pakistan, .pk domains, Pakistani addresses) - check the website, not only the country field, which is often wrong. Still no Indian, Israeli or Iranian suppliers.
- Do not write the destination country in RFQs (no 'Destination: Pakistan'); the supplier quotes EXW.
- Customer replies and offers: from the NIKEON mailbox (sales@ngt-fzco.ae, or the NIKEON mailbox the customer wrote to) in the customer's thread.
EOF
sed -i "s/write 'Destination: Pakistan'/remove it/; s/Location (write 'Destination: Pakistan')/Location (remove it)/" prompts/*.md
grep -c "ALL INQUIRIES = NIKEON" CLAUDE.md; grep -c "Destination: Pakistan" prompts/*.md || true
echo SETUP6 OK
