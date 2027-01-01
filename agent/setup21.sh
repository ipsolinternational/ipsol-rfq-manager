#!/bin/bash
# 2-Jan-2027 (Ahmad): ONE RFQ email per supplier, always signed.
# Run as claudebot:  bash ~/ipsol-agent/setup21.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
python3 - <<'PY'
import re
p = "CLAUDE.md"; s = open(p).read()
s = re.sub(r"\n## ONE RFQ EMAIL PER SUPPLIER .*?(?=\n## |\Z)", "", s, flags=re.S)
s += """
## ONE RFQ EMAIL PER SUPPLIER (Ahmad, 2-Jan-2027; every RFQ, every job)
- Each supplier receives exactly ONE email for an RFQ: the RFQ invitation that goes out on submit, with the RFQ PDF attached and the company RFQ template text (NIKEON - Supplier RFQ / IPSOL - Supplier RFQ) that ends with the mailbox signature.
- Put every detail (scope, revision changes, deadline, EXW, documents required) INTO the RFQ's message_for_supplier BEFORE submitting: start from the company template text, add your paragraph(s) above its 'Best Regards' block, and keep the template's signature block exactly as it is. Never replace the template with a short message of your own.
- NEVER send a separate new email to a supplier after the RFQ is submitted (no 'details' email, no 'revised items' email, no second invitation). The app now refuses it.
- A later question, clarification or revision for a supplier goes ONLY as a reply in that supplier's existing thread (Reply in the RFQ supplier tile), and only when there is something new to say.
- REVISIONS (revised BOM, spec change, added/removed items, quantity change) on a case whose RFQ is already out:
  * Suppliers who already received the original RFQ (above all those who quoted) get the revision ONLY as a REPLY in their existing thread of the ORIGINAL RFQ (Reply in that RFQ's supplier tile), never a new RFQ: list clearly what changed (items added, removed, changed - with the new specs), attach the revised documents (masked, no customer name), and ask them to revise their offer by the internal due date. One reply per supplier.
  * Do NOT create a new RFQ for suppliers who are already on the original RFQ.
  * A new RFQ is made ONLY for suppliers who were NOT on the original RFQ (e.g. new capable suppliers for newly added items), and each of them gets its single invitation.
  * Record the revision in the case (Agent Question / comment) and cost the revised offers against the revised scope.
"""
open(p, "w").write(s)
PY
echo "rule: $(grep -c 'ONE RFQ EMAIL PER SUPPLIER' CLAUDE.md)"
echo SETUP21 OK
