#!/bin/bash
# Process one case now, end to end up to drafts and Agent Questions:
#   bash ~/ipsol-agent/run-case.sh CRM-OPP-2026-00297 [sonnet|opus]
CASE=$1; MODEL=${2:-sonnet}
[ -z "$CASE" ] && { echo "usage: run-case.sh CRM-OPP-YYYY-NNNNN [model]"; exit 1; }
cd ~/ipsol-agent || exit 1
set -a; . ./.erp.env; set +a
CHECK=$(cat state/check_mode 2>/dev/null || echo 1)
mkdir -p tmp logs
cat > tmp/case_prompt.md <<P
TASK: process ONE case now: $CASE. CHECK_MODE=$CHECK. Follow CLAUDE.md and every hard rule. Read the learned rules first.
1. Read the Opportunity $CASE, its comments, and every Communication linked to it (content AND attachments: PDF, Excel, Word, images). This is the customer's inquiry.
2. Complete the case like the intake job (prompts/intake.md): the real customer (find the existing Customer; never create a duplicate; if unsure, ask Ahmad with an Agent Question and continue), company (IPSOL or NIKEON as set), the customer's RFQ / reference number, the customer deadline and the internal due date (customer deadline minus 2 days; customer gave none -> today + 5 days) with a 'CLAUDE-DEADLINE' comment, the required origin (comment 'CLAUDE-ORIGIN') and one Opportunity Item per line with qty/uom and a readable description (prompts/intake.md item rules). Specs exactly as the customer wrote them, never invented.
2b. Then the ACKNOWLEDGEMENT AND ORIGIN steps of prompts/intake.md (A-E).
3. Then, only if the ORIGIN GATE in prompts/rfq.md is passed, source suppliers and create the RFQ exactly as prompts/rfq.md says for a new case (CHECK_MODE=$CHECK: 1 = DRAFT + an Approval question for Ahmad).
3b. FINAL SIMPLIFIED FLOW in CLAUDE.md overrides: automatic plain acknowledgement, no origin gate, RFQ submitted automatically.
4. Anything unclear: ONE Agent Question, then carry on with what is clear.
End with a short report: customer, items added, deadline, RFQ (draft/sent) and number of suppliers, questions raised.
P
echo "$(date '+%F %T') case $CASE model=$MODEL check_mode=$CHECK" | tee -a logs/case.log
~/.local/bin/claude -p "$(cat tmp/case_prompt.md)" --model "$MODEL" --max-turns 120 \
  --allowedTools "Bash(curl:*)" "Bash(python3:*)" "Bash(unzip:*)" "Bash(echo:*)" "Read" "Write" "Edit" 2>&1 | tee -a logs/case.log
