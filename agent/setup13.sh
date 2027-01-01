#!/bin/bash
# 1-Jan-2027 (Ahmad): supplier replies go straight out - no review, no 'Check draft reply' questions.
# Run as claudebot:  bash ~/ipsol-agent/setup13.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
echo 0 > state/check_mode
grep -q "SUPPLIER REPLIES AUTOMATIC" CLAUDE.md || cat >> CLAUDE.md <<'EOF'

## SUPPLIER REPLIES AUTOMATIC (Ahmad, 1-Jan-2027; overrides every 'draft reply' / 'Check' rule for suppliers)
- Every reply to a SUPPLIER is decided by Claude and SENT straight away (ipsol_comms.services.dispatch.send_conversation from the RFQ mailbox): confirmations, missing-point requests, best-price requests, thanks for regrets, reminders, answers to technical questions that the RFQ/case documents can answer, supplier introductions/catalogues (short thanks, say we will include them in relevant RFQs, classify their supplier group). No draft comments, no 'Check draft reply' questions.
- Ask Ahmad (kind Question) ONLY for what Claude cannot decide: price negotiation or commercial commitments, forms/contracts needing a signature, a technical point only the customer can answer, a complaint or dispute. In that case still send the supplier 'We are checking these points with our technical team and will revert shortly.'
- Old drafts: for every comment 'CLAUDE-DRAFT-REPLY <communication>' with no later Sent email to that supplier on that RFQ, send the draft now (adjust it if it does not answer the supplier's questions), then set the matching open 'Check draft reply ...' question to status Done with outcome 'sent automatically <communication>'.
EOF
grep -q "SUPPLIER REPLIES AUTOMATIC" prompts/replies.md || cat >> prompts/replies.md <<'EOF'

SUPPLIER REPLIES AUTOMATIC (CLAUDE.md) overrides CHECK_MODE in this file: always send the reply; handle the old CLAUDE-DRAFT-REPLY drafts and their Check questions as CLAUDE.md says, at the start of every run.
EOF
echo "check_mode: $(cat state/check_mode)  rule: $(grep -c 'SUPPLIER REPLIES AUTOMATIC' CLAUDE.md prompts/replies.md | awk -F: '{s+=$2} END {print s}')"
echo SETUP13 OK
