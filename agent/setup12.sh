#!/bin/bash
# 1-Jan-2027 (Ahmad): customer conversations always from an IPSOL mailbox.
# Run as claudebot:  bash ~/ipsol-agent/setup12.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
python3 - <<'PY2'
import re
p = "CLAUDE.md"; s = open(p).read()
s = re.sub(r"\n## CUSTOMER MAILBOX RULE .*?(?=\n## |\Z)", "", s, flags=re.S)
open(p, "w").write(s)
PY2
grep -q "CUSTOMER MAILBOX RULE" CLAUDE.md || cat >> CLAUDE.md <<'EOF'

## CUSTOMER MAILBOX RULE (Ahmad, 1-Jan-2027; overrides every earlier 'NIKEON mailbox' / 'sales@ngt-fzco.ae' instruction for customers)
- Every email to a CUSTOMER (acknowledgement, clarification, offer, follow-up, PO acknowledgement, any reply) goes by the customer's COUNTRY (Customer address country, else territory; unknown = Pakistan), even though the case is a NIKEON case:
  - PAKISTANI customer: wrote to ahmad.ali@ipsol-intl.com (in the To/CC of their email) -> send from ahmad.ali@ipsol-intl.com; any other mailbox (sales@, info@, rafia@, crm@, NIKEON mailboxes) -> send from sales@ipsol-intl.com. Never sales@ngt-fzco.ae (ERPNext refuses it).
  - FOREIGN customer (UAE and every other country): send from sales@ngt-fzco.ae.
- Still reply in the customer's own thread (reply_to_communication = their email), quoting the earlier emails.
- Supplier emails (RFQs and replies to suppliers) are unchanged: proc@ngt-fzco.ae.
EOF
sed -i "s/sender = the NIKEON mailbox: the NIKEON mailbox the customer wrote to, else sales@ngt-fzco.ae/sender = per the CUSTOMER MAILBOX RULE/; s/sender: the NIKEON mailbox the customer wrote to, else sales@ngt-fzco.ae/sender: per the CUSTOMER MAILBOX RULE (Pakistani: ahmad.ali@ipsol-intl.com if the customer wrote to it, else sales@ipsol-intl.com; foreign: sales@ngt-fzco.ae)/; s/from the NIKEON mailbox (sales@ngt-fzco.ae, or the NIKEON mailbox the customer wrote to)/per the CUSTOMER MAILBOX RULE/" CLAUDE.md prompts/*.md
echo "rule: $(grep -c 'CUSTOMER MAILBOX RULE' CLAUDE.md)  sales@ngt left as customer sender: $(grep -c 'else sales@ngt-fzco.ae' CLAUDE.md prompts/*.md | awk -F: '{s+=$2} END {print s}')"
echo SETUP12 OK
