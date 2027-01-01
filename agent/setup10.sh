#!/bin/bash
# 1-Jan-2027 (Ahmad) FINAL SIMPLIFIED FLOW - no waiting on questions:
#  - every inquiry: automatic plain acknowledgement (no technical or origin questions)
#  - RFQs: created AND submitted automatically to every supplier in ERPNext / the finder database who can supply the items
# Run as claudebot:  bash ~/ipsol-agent/setup10.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
grep -q "FINAL SIMPLIFIED FLOW" CLAUDE.md || cat >> CLAUDE.md <<'EOF'

## FINAL SIMPLIFIED FLOW (Ahmad, 1-Jan-2027) - OVERRIDES every earlier rule about acknowledgements, origin questions and RFQ approval
1. ACKNOWLEDGEMENT, every new inquiry, sent AUTOMATICALLY whatever CHECK_MODE is, once the case (customer, items, reference, deadline) is saved. No approval question. No technical, spec or origin questions in it. Check first that no acknowledgement was already sent on the case. Send with ipsol_comms.services.dispatch.send_conversation {doctype:'Opportunity', name:case, sender: the NIKEON mailbox the customer wrote to, else sales@ngt-fzco.ae, to: customer sender, cc: their cc without our own addresses, subject 'Re: <their subject>', reply_to_communication: their email, attachments '[]'}. Text exactly:
   'Dear Mr./Ms. <Name>,<br><br>Thank you for your enquiry (your ref. <ref>). We acknowledge receipt, and our team is working on it. We will revert with our offer at the earliest. If we need any further information, we will contact you.<br><br>Best regards,'
   (leave out '(your ref. <ref>)' if there is no reference). Then Comment 'CLAUDE-ACK sent <communication>'.
2. NO ORIGIN GATE, NO ORIGIN QUESTIONS: never ask Ahmad or the customer for the origin and never hold an RFQ for it. Use what the inquiry says: a named brand/make -> the OEM plus its authorised distributors, plus other reputable makers if 'or equivalent'; customer-stated countries -> only those countries; nothing stated -> suppliers from every allowed country.
3. RFQs are created AND SUBMITTED AUTOMATICALLY, whatever CHECK_MODE is. No draft, no approval question. Invite EVERY supplier who can really supply the items: all ERPNext suppliers in the matching supplier groups (with a valid email, not 'Do Not Contact' / 'Invalid Email', not 'Not Our Product' for this group), plus companies from the finder database (python3 ~/ipsol-agent/finder/find_suppliers.py "<group or keyword>" <country or ''> 100) added as Supplier + Contact with no duplicates. Still never Pakistani, Indian, Israeli or Iranian companies, one email per company, customer confidentiality unchanged, no destination country in the text. If ERPNext refuses submission for a confidentiality token, reword and submit again.
4. Existing DRAFT RFQs made by Claude (owner claude.agent) for open cases: apply rule 3 (add missing suppliers) and submit them.
5. Questions to Ahmad are only for real blockers the system cannot decide itself (commercial decisions, customer complaints, confidentiality refusals that cannot be reworded). Everything else: decide and act, and report it in the job's summary.
EOF
grep -q "FINAL SIMPLIFIED FLOW" prompts/rfq.md || cat >> prompts/rfq.md <<'EOF'

FINAL SIMPLIFIED FLOW (CLAUDE.md) overrides this file: no ORIGIN GATE, no BRAND GATE holding, no drafts, no approval questions. Every case with items and a future deadline and no submitted RFQ gets its RFQ created and submitted now, to every supplier who can supply; existing Claude draft RFQs are completed and submitted.
EOF
grep -q "FINAL SIMPLIFIED FLOW" prompts/intake.md || cat >> prompts/intake.md <<'EOF'

FINAL SIMPLIFIED FLOW (CLAUDE.md) overrides the acknowledgement and origin steps above: send the plain acknowledgement automatically (rule 1), ask no origin or spec questions, create no 'Acknowledge' or 'Origin' question.
EOF
python3 - <<'PY'
p = "precheck.py"; s = open(p).read()
old = '        rfq = api("/api/resource/Request for Quotation", filters=[["opportunity", "=", o["name"]]], fields=["name", "docstatus"]).get("data", [])\n        if not rfq: work.append(o)'
new = '        rfq = api("/api/resource/Request for Quotation", filters=[["opportunity", "=", o["name"]], ["docstatus", "<", 2]], fields=["name", "docstatus"]).get("data", [])\n        if not any(r["docstatus"] == 1 for r in rfq): work.append(o)'
if old in s:
    s = s.replace(old, new); open(p, "w").write(s); print("precheck: drafts now count as work")
PY
grep -q "FINAL SIMPLIFIED FLOW" run-case.sh || sed -i 's|^4. Anything unclear:|3b. FINAL SIMPLIFIED FLOW in CLAUDE.md overrides: automatic plain acknowledgement, no origin gate, RFQ submitted automatically.\n4. Anything unclear:|' run-case.sh
( crontab -l 2>/dev/null | grep -v "run-job.sh rfq"; echo "28 9-20 * * * ~/ipsol-agent/run-job.sh rfq sonnet >> ~/ipsol-agent/logs/rfq.log 2>&1" ) | crontab -
echo "rfq schedule: $(crontab -l | grep 'run-job.sh rfq')"
echo "claude.md: $(grep -c 'FINAL SIMPLIFIED FLOW' CLAUDE.md)  rfq: $(grep -c 'FINAL SIMPLIFIED FLOW' prompts/rfq.md)  intake: $(grep -c 'FINAL SIMPLIFIED FLOW' prompts/intake.md)  run-case: $(grep -c 'FINAL SIMPLIFIED FLOW' run-case.sh)"
echo SETUP10 OK
