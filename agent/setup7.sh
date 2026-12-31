#!/bin/bash
# 1-Jan-2027 (Ahmad): after customer + items are in, acknowledge the inquiry and settle the origin.
# Run as claudebot:  bash ~/ipsol-agent/setup7.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
grep -q "ACKNOWLEDGEMENT AND ORIGIN" prompts/intake.md || cat >> prompts/intake.md <<'EOF'

ACKNOWLEDGEMENT AND ORIGIN (replaces the acknowledgement and origin bullets above, for every NEW_INQUIRY):
A. Only after the customer, contact, items, reference and deadline are saved on the case.
B. Check that no acknowledgement went to this customer on this case already (a Sent email in the thread, or an Agent Question 'Acknowledge ...' for this case). If one did, skip A-D.
C. Origin: read the customer's email, attachments and the item specs for an origin / approved makes / vendor list rule.
   - Stated -> Comment 'CLAUDE-ORIGIN: <origin> (<where you found it>)'.
   - Not stated -> check the learned rules first (e.g. a rule for this customer). Still unknown -> Comment 'CLAUDE-ORIGIN: not stated', and the acknowledgement asks the customer, AND the Agent Question asks Ahmad (whichever answers first wins).
D. Acknowledgement text (sender = the NIKEON mailbox: the NIKEON mailbox the customer wrote to, else sales@ngt-fzco.ae; reply in the customer's thread, reply_to_communication = their email; to = sender, cc = their cc without our own addresses; subject 'Re: <their subject>'):
   'Dear Mr./Ms. <Name>,
   Thank you for your enquiry for <scope> (your ref. <ref>). We acknowledge receipt, and our team has started working on it. We will submit our best techno-commercial offer on or before <customer deadline in words, or 'at the earliest'>.'
   + if origin not stated: 'To offer the most suitable makes, kindly confirm the acceptable country of origin / makes for these items (e.g. Europe, USA, Japan, China), or any approved vendor list.'
   + if specs are missing for some items: one short line listing what is needed (e.g. 'Kindly also confirm the end connection and pressure class for items 4, 8 and 9.').
   'Best regards,'  (the signature is added automatically)
   - CHECK_MODE=1: do NOT send. Agent Question kind Approval 'Acknowledge <case> - <customer>' with reference_doctype 'Communication', reference_name = the customer's email, suggested_answer = the text, and in question: to, cc, sender, subject, plus 'Origin: <found / not stated>' and 'Ahmad: if you know the origin, write it in your answer'. One question only (it replaces the separate 'Check new case' question).
   - CHECK_MODE=0: send it with ipsol_comms.services.dispatch.send_conversation {doctype:'Opportunity', name:case, ...}. If origin was not stated, also an Agent Question kind Question 'Origin for <case>' for Ahmad.
E. NO RFQ BEFORE THE ORIGIN IS CLEAR: the RFQ job only sources a case once it has a 'CLAUDE-ORIGIN: <countries>' comment from the customer, Ahmad or a learned rule (not 'not stated').
EOF
# already-run setup7: replace the old rule E
sed -i "s/^E\. The RFQ job waits for the origin only until the next RFQ run.*/E. NO RFQ BEFORE THE ORIGIN IS CLEAR: the RFQ job only sources a case once it has a 'CLAUDE-ORIGIN: <countries>' comment from the customer, Ahmad or a learned rule (not 'not stated')./" prompts/intake.md
grep -q "ORIGIN GATE" prompts/rfq.md || cat >> prompts/rfq.md <<'EOF'

ORIGIN GATE (Ahmad, 1-Jan-2027; applies before step 2 for every new case and top-up): the supplier countries must be clear BEFORE any RFQ is created.
- Allowed countries come only from a comment 'CLAUDE-ORIGIN: <countries>' given by the customer, by Ahmad, or by a learned rule (Agent Question rule). 'CLAUDE-ORIGIN: not stated' or no comment = NOT clear.
- Not clear -> create NO RFQ (not even a draft). If there is no Open Agent Question about the origin for this case, create one kind Question 'Which supplier countries for <case>?' with the items in one line, the customer's deadline, and suggested_answer 'Europe, USA, Japan, China'. Skip the case and report it as 'waiting for origin'.
- If the internal due date is within 3 days and the origin is still not clear, make that question's subject start with 'URGENT origin -'.
- Clear -> invite only suppliers located in those countries (check the website/address, not just the country field), and state the countries in the RFQ approval question.
EOF
grep -q "ORIGIN ANSWER" prompts/answers.md || cat >> prompts/answers.md <<'EOF'
ORIGIN ANSWER: when Ahmad's answer to an 'Acknowledge ...' or 'Origin for ...' question names an origin, add Comment 'CLAUDE-ORIGIN: <origin> (Ahmad)' on the case before anything else; if the answer is 'send', send the acknowledgement (as for other Approvals).
EOF
grep -q "ORIGIN REPLY" prompts/customer.md || cat >> prompts/customer.md <<'EOF'

ORIGIN REPLY: if the customer answers the origin / makes question, add Comment 'CLAUDE-ORIGIN: <origin> (customer, <date>)' on the case, and if an RFQ is still a draft, update its suppliers to match; if the RFQ was already sent and the answer excludes some origins, list the affected suppliers in an Agent Question kind Check (do not email them).
EOF
grep -q "ACKNOWLEDGEMENT AND ORIGIN" run-case.sh || sed -i 's|^3. Then source suppliers|2b. Then the ACKNOWLEDGEMENT AND ORIGIN steps of prompts/intake.md (A-E).\n3. Then source suppliers|' run-case.sh
grep -c "ACKNOWLEDGEMENT AND ORIGIN" prompts/intake.md run-case.sh; grep -c "ORIGIN" prompts/answers.md prompts/customer.md prompts/rfq.md
echo SETUP7 OK
