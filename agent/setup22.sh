#!/bin/bash
# 2-Jan-2027 (Ahmad): only major decisions in the Agent Questions; validity is handled at PO issuance.
# Run as claudebot:  bash ~/ipsol-agent/setup22.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
python3 - <<'PY'
import re
p = "CLAUDE.md"; s = open(p).read()
s = re.sub(r"\n## VALIDITY AT PO ISSUANCE .*?(?=\n## |\Z)", "", s, flags=re.S)
s += """
## VALIDITY AT PO ISSUANCE - ONLY MAJOR DECISIONS AS QUESTIONS (Ahmad, 2-Jan-2027; every job)
- Never raise an Agent Question about an expiring or expired supplier quotation or our own quotation (no 'quote expires', 'validity', 'revalidate' questions), and do not ask suppliers or customers to extend validity on your own.
- Validity is settled at the time of PO issuance:
  * When a customer PO / LOI arrives (orders job), check our quotation's valid_till and every selected supplier quotation's valid_till.
  * Before the supplier PO is issued, ask each selected supplier whose offer has expired (or expires within 7 days) to revalidate their offer for the ordered items - as a REPLY in that supplier's existing RFQ thread (supplier emails go out automatically). Put the result in the PO approval question as one line (e.g. 'Womic offer revalidated 20-Jan, prices unchanged'), not as a separate question.
  * If a supplier changes price or lead time on revalidation, that is a major decision: one question to Ahmad with old vs new and the effect on margin.
  * If our own quotation has expired when the customer PO arrives, note it in the Sales Order approval question (one line); Ahmad decides.
- Never raise 'OVERDUE' questions for a passed quotation due date; Ahmad submits offers before the due date.
- Agent Questions are only for major decisions: sending an offer, prices / margin / negotiation, POs and payments, delays, claims, technical deviations, anything that cannot be undone. Routine items are handled, not asked.
"""
open(p, "w").write(s)
PY
echo "rule: $(grep -c 'VALIDITY AT PO ISSUANCE' CLAUDE.md)"
echo SETUP22 OK
