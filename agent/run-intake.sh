#!/bin/bash
# Free pre-check: wakes Claude only when NEW customer emails exist in the inquiry mailboxes.
# Uses the email's own date (communication_date), not the ERPNext record date, so the ~1,000
# old emails imported during the server move are never sent to Claude. Newest first.
cd ~/ipsol-agent || exit 1
exec 9>state/intake.lock; flock -n 9 || exit 0
set -a; . ./.erp.env; set +a
CHECK=$(cat state/check_mode 2>/dev/null || echo 1)
NOW=$(date '+%Y-%m-%d %H:%M:%S')
SINCE=$(cat state/intake_email_since 2>/dev/null || date -d '-3 days' '+%Y-%m-%d %H:%M:%S')
ACCTS='["Ahmad Ali Khan","Rafia Farooq","SALES IPSOL INTERNATIONAL","SALES NIKEON","IPSOL INTERNATIONAL","NIKEON GENERAL TRADING","CRM IPSOL","CRM NIKEON"]'
FILTERS=$(python3 -c "import json,sys;print(json.dumps([['communication_medium','=','Email'],['sent_or_received','=','Received'],['email_account','in',json.loads(sys.argv[1])],['communication_date','>',sys.argv[2]]]))" "$ACCTS" "$SINCE")
curl -s -G -H "Authorization: token $ERP_KEY:$ERP_SECRET" https://erp.ipsol-intl.com/api/resource/Communication \
  --data-urlencode "filters=$FILTERS" --data-urlencode 'fields=["name","sender","subject","email_account","reference_doctype","reference_name","communication_date"]' \
  --data-urlencode "order_by=communication_date desc" --data-urlencode "limit_page_length=100" -o tmp/raw.json || exit 1
python3 - <<'PY' || exit 0
import json, os, re
d = json.load(open("tmp/raw.json")).get("data", [])
seen = set(open("state/handled.txt").read().split()) if os.path.exists("state/handled.txt") else set()
OWN = ("@ipsol-intl.com", "@ngt-fzco.ae")
SYSTEM = re.compile(r"(noreply|no-reply|mailer-daemon|postmaster|notifications?@|github\.com|linkedin\.com|wordpress|namecheap)", re.I)
new = []
for x in d:
    s = (x.get("sender") or "").lower()
    if x["name"] in seen or s.endswith(OWN) or SYSTEM.search(s):
        continue
    new.append(x)
new = new[:25]
json.dump(new, open("tmp/new_emails.json", "w"), indent=1)
raise SystemExit(0 if new else 1)
PY
echo "$(date '+%F %T') intake: $(python3 -c "import json;print(len(json.load(open('tmp/new_emails.json'))))") new emails, check_mode=$CHECK"
sed "s/__CHECK__/$CHECK/" prompts/intake.md > tmp/intake_prompt.md
~/.local/bin/claude -p "$(cat tmp/intake_prompt.md)" --model sonnet --max-turns 60 \
  --allowedTools "Bash(curl:*)" "Bash(python3:*)" "Bash(unzip:*)" "Bash(echo:*)" "Read" "Write" "Edit" \
  && echo "$NOW" > state/intake_email_since
rm -f tmp/*.pdf tmp/*.xlsx 2>/dev/null
