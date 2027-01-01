#!/bin/bash
# 1-Jan-2027 (Ahmad, final): greet the email recipient by name - 'Dear <last name>,' (no Mr./Ms.);
# 'Dear Sir/Ma'am,' only when no person's name is known. Replaces the setup11 rule.
# Run as claudebot:  bash ~/ipsol-agent/setup18.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
python3 - <<'PY'
import re
p = "CLAUDE.md"; s = open(p).read()
s = re.sub(r"\n## SALUTATION RULE .*?(?=\n## |\Z)", "", s, flags=re.S)
s += """
## SALUTATION RULE (Ahmad, 1-Jan-2027, final; every email to customers and suppliers, every job)
- Greet the person the email is addressed to (the first To recipient) by name: 'Dear <last name>,' - no Mr., Ms., Mrs. (e.g. Muhammad Naeem -> 'Dear Naeem,', Muhammad Hanzala -> 'Dear Hanzala,', Riaz Ahmed Khanzada -> 'Dear Khanzada,'). Chinese names written family name first (e.g. 'Wang Li' from a Chinese company): 'Dear Wang,'.
- Take the name from the recipient's own email signature, the From display name of their email, or their Contact in ERPNext - never guess from the address alone unless it is clearly the name (e.g. muhammad.naeem@ -> Naeem).
- Only when no person's name is known (info@, sales@, procurement@ mailboxes, bulk RFQs to many suppliers): 'Dear Sir/Ma'am,'.
"""
open(p, "w").write(s)
PY
echo "rule: $(grep -c 'SALUTATION RULE' CLAUDE.md)  final: $(grep -c 'Greet the person the email is addressed to' CLAUDE.md)"
echo SETUP18 OK
