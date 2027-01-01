#!/bin/bash
# 1-Jan-2027 (Ahmad): offer handling best practice - capture first, clarify at once, re-check on the answer;
# price-outlier and supplier-reliability checks before any costing.
# Run as claudebot:  bash ~/ipsol-agent/setup15.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
grep -q "OFFER HANDLING FLOW" CLAUDE.md || cat >> CLAUDE.md <<'EOF'

## OFFER HANDLING FLOW (Ahmad, 1-Jan-2027; replies job, run-case and the quotes batch)
When a supplier's offer arrives (email text or attachment), in the SAME run:
1. CAPTURE: set_response 'Quotation Received' and create / fill the DRAFT Supplier Quotation with the actual prices at once (never wait for clarifications before capturing prices).
2. TECHNICAL CHECK, line by line, against the case items (type, size, rating/schedule, material grade, ends, standard, quantity, certificates, origin rule, brand if mandated) and the commercial points (EXW basis, currency, unit vs line total, lead time, validity, payment terms, items not quoted).
3. PRICE CHECK per line against the other offers of the case: more than 25 % BELOW the median of the other offers = 'price outlier' (possible wrong grade, wrong unit or bait price); more than 60 % above = 'high'.
4. CLARIFY AUTOMATICALLY: if anything is missing, deviating, unclear or a price outlier, send the supplier ONE consolidated technical-clarification email at once (send_conversation from the RFQ mailbox, in their thread), e.g.
   'Dear Sir/Ma'am, Thank you for your offer <their ref>. To complete our technical evaluation, kindly confirm the following: 1) Item <no.> <item>: <question, e.g. please confirm the offered material is SA-335 P11 seamless and the price is per metre> ... Please also confirm <validity / lead time / payment terms / origin> and list any deviations from our RFQ. Your early reply is appreciated.'
   Set the SQ technical status 'Clarification Needed' with the open points in the note, and comment 'CLAUDE-TECH-CLAR <communication>' on the RFQ. Never reveal the customer or other suppliers' prices; never ask the customer here.
5. FOLLOW-UP: no answer after 2 working days -> one reminder; still no answer 1 day before the internal due date -> keep the SQ but treat the open lines as not acceptable.
6. ON THE ANSWER: update the SQ (prices, grades, validity), re-run the technical check and set 'Acceptable' / 'Acceptable with Deviation' (deviations listed) / 'Not Acceptable'.
7. COSTING uses only lines that are Acceptable or Acceptable with Deviation and not unexplained price outliers.

## SUPPLIER RELIABILITY (Ahmad, 1-Jan-2027)
- Before choosing a supplier for a costing, rate it: TRUSTED = supplied or quoted us reliably before, or a verifiable manufacturer/established exporter (own domain website with products, address, years in business, consistent identity); UNVERIFIED = no independent footprint, identity unclear, free-mail, or names that copy a known mill; REJECT = estimate only / not a firm offer / suspect prices not explained.
- Build the quotation from TRUSTED suppliers (cheapest per line among them). If an unverified supplier is much cheaper, make a second draft quotation 'cheapest' and mark the risk in the approval question; never mix unverified suppliers into the recommended option without saying so.
- Approval question lists each chosen supplier with its rating and, for unverified ones, the checks needed before a PO (business licence, mill name + sample MTC, video call, third-party inspection, LC/CAD instead of 100 % TT advance).
EOF
grep -q "OFFER HANDLING FLOW" prompts/replies.md || cat >> prompts/replies.md <<'EOF'

OFFER HANDLING FLOW and SUPPLIER RELIABILITY (CLAUDE.md) apply to every supplier offer in this job: capture -> technical + price check -> one clarification email at once -> follow-up -> re-check on the answer.
EOF
grep -q "OFFER HANDLING FLOW" prompts/eval.md || cat >> prompts/eval.md <<'EOF'

Apply OFFER HANDLING FLOW step 7 and SUPPLIER RELIABILITY (CLAUDE.md): recommended quotation from trusted suppliers only; optional second 'cheapest' draft with the risk stated.
EOF
grep -q "OFFER HANDLING FLOW" run-quotes.sh || sed -i "s|^9. Comment on the case|8b. Apply OFFER HANDLING FLOW (send clarification emails for open points now) and SUPPLIER RELIABILITY (trusted suppliers for the main quotation; a second 'cheapest' draft only if unverified suppliers are much cheaper) from CLAUDE.md.\n9. Comment on the case|" run-quotes.sh
echo "claude.md: $(grep -c 'OFFER HANDLING FLOW' CLAUDE.md)  replies: $(grep -c 'OFFER HANDLING FLOW' prompts/replies.md)  eval: $(grep -c 'OFFER HANDLING FLOW' prompts/eval.md)  quotes: $(grep -c 'OFFER HANDLING FLOW' run-quotes.sh)"
echo SETUP15 OK
