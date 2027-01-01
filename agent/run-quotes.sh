#!/bin/bash
# Batch: for every open case due from FROM_DATE up to TO_DATE, turn supplier replies into Supplier Quotations,
# evaluate, cost and make the DRAFT customer Quotation(s) for Ahmad. One Claude run per case, in due-date order.
#   bash ~/ipsol-agent/run-quotes.sh [FROM_DATE] [TO_DATE] [model]      e.g. run-quotes.sh 2026-12-20 2027-01-06 sonnet
FROM=${1:-2026-12-20}; TO=${2:-$(date -d '+5 days' +%F)}; MODEL=${3:-sonnet}
cd ~/ipsol-agent || exit 1
exec 9>state/quotes.lock; flock -n 9 || { echo "a batch is already running"; exit 0; }
set -a; . ./.erp.env; set +a
mkdir -p tmp logs
python3 - "$FROM" "$TO" > tmp/quote_cases.txt <<'PY'
import json, os, subprocess, sys
H = f"Authorization: token {os.environ['ERP_KEY']}:{os.environ['ERP_SECRET']}"
def api(path, **p):
    a = ["curl", "-s", "-G", "-H", H, "https://erp.ipsol-intl.com" + path.replace(" ", "%20")]
    for k, v in p.items():
        a += ["--data-urlencode", f"{k}={v if isinstance(v, str) else json.dumps(v)}"]
    return json.loads(subprocess.check_output(a) or b"{}").get("data", [])
opps = api("/api/resource/Opportunity", filters=[["status", "=", "Open"],
           ["custom_customer_quotation_deadline", "between", [sys.argv[1], sys.argv[2] + " 23:59:59"]]],
           fields=["name", "customer_name", "custom_customer_quotation_deadline"],
           order_by="custom_customer_quotation_deadline asc", limit_page_length=300)
for o in opps:
    if "own stock" in (o.get("customer_name") or "").lower() or (o.get("customer_name") or "").upper().startswith("IPSOL"):
        continue
    if api("/api/resource/Quotation", filters=[["opportunity", "=", o["name"]], ["docstatus", "=", 1]], fields=["name"]):
        continue  # already quoted
    rfqs = [r["name"] for r in api("/api/resource/Request for Quotation", filters=[["opportunity", "=", o["name"]], ["docstatus", "=", 1]], fields=["name"])]
    if not rfqs:
        continue
    got = api("/api/resource/Communication", filters=[["reference_doctype", "=", "Request for Quotation"], ["reference_name", "in", rfqs],
              ["sent_or_received", "=", "Received"]], fields=["name"], limit_page_length=1)
    sqs = api("/api/resource/Supplier Quotation", filters=[["opportunity", "=", o["name"]]], fields=["name"], limit_page_length=1)
    if got or sqs:
        print(o["name"])
PY
N=$(wc -l < tmp/quote_cases.txt)
echo "$(date '+%F %T') quotes batch $FROM..$TO: $N cases, model=$MODEL" | tee -a logs/quotes.log
i=0
while read -r CASE; do
  i=$((i+1))
  echo "$(date '+%F %T') [$i/$N] $CASE" | tee -a logs/quotes.log
  cat > tmp/quote_prompt.md <<P
TASK: make the customer quotation for ONE case now: $CASE (its due date may have passed: Ahmad will still submit). Follow CLAUDE.md and every hard rule (never submit Quotations, POs, Payments or JEs; never email the customer or suppliers in this task). Read the learned rules first.
1. SUPPLIER OFFERS: read every supplier email on the case's submitted RFQs (Communication where reference_doctype = Request for Quotation and reference_name = each RFQ, with attachments). For each supplier that sent a real offer: ipsol_comms.services.suppliers.set_response {rfq, supplier, status:'Quotation Received', communication, create_quotation:0} if not set yet, then ipsol_comms.services.suppliers.create_quotations {rfq} (draft Supplier Quotations, never duplicates). Regrets / no stock / not our product / bounces: set the matching status.
2. Fill every draft Supplier Quotation with the ACTUAL offer (currency, conversion_rate, incoterm, unit rate per item - never a line total -, qty, lead time, validity valid_till, payment terms, deviations). Items not quoted: remove from that SQ. Unreadable offer: comment 'CLAUDE: could not read offer'. Keep DRAFT.
3. Technical check per line against the customer's requirement, then ipsol_comms.services.comparison.set_technical {supplier_quotation, status, note}.
4. Comparison (ipsol_comms.services.comparison.case_comparison) and choice per item: lowest acceptable offer (convert currencies; EXW vs CFR noted); one supplier if within ~5 % of the cheapest mix. Option 1 best value, option 2 alternative make/origin where offers allow.
5. Costing: ipsol_comms.services.comparison.costing_from_selection {opportunity, selection, margin: 20}; basis EXW unless the customer asked CFR/CIF/FOB/DAP (then freight from a forwarder quote in the case, else your clearly marked estimate, + USD 500 lumpsum in documentation_cost).
6. Draft customer Quotation from each costing: ipsol_comms.services.costing.make_quotation {costing_sheet}. An existing DRAFT quotation for the case: update it from the new costing instead of making another. Never submit.
7. Items with no acceptable offer: leave them out of the quotation and list them. No offer at all for the case: no quotation; say so.
8. ONE Agent Question kind Approval 'Approve quotation <quotation> - <case> - <customer>' with: customer due date (and 'PAST DUE' if passed), offers received per item, chosen suppliers, cost, margin, selling total, basis, lead time, validity, missing items, and the customer's offer format (Customer field Offer Format). Ahmad approves by submitting the Quotation.
8a. Apply ONE ORIGIN PER CASE - TWO QUOTATIONS (CLAUDE.md) in steps 4-6: Quotation 1 same country, Quotation 2 best price overall, one Approval question for both.
8b. Apply OFFER HANDLING FLOW (send clarification emails for open points now) and SUPPLIER RELIABILITY (trusted suppliers for the main quotation; a second 'cheapest' draft only if unverified suppliers are much cheaper) from CLAUDE.md.
9. Comment on the case 'CLAUDE-EVAL-DONE: <n> offers; quotation <name> (<total>)' or 'CLAUDE-EVAL-DONE: no offers'.
End with ONE line: case | customer | offers | quotation | total | missing items.
P
  timeout 40m ~/.local/bin/claude -p "$(cat tmp/quote_prompt.md)" --model "$MODEL" --max-turns 150 \
    --allowedTools "Bash(curl:*)" "Bash(python3:*)" "Bash(unzip:*)" "Bash(echo:*)" "Read" "Write" "Edit" 2>&1 | tail -3 | tee -a logs/quotes.log
  rm -f tmp/*.pdf tmp/*.xlsx 2>/dev/null
done < tmp/quote_cases.txt
echo "$(date '+%F %T') quotes batch finished" | tee -a logs/quotes.log
