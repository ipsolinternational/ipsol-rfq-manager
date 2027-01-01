#!/bin/bash
# 1-Jan-2027 (Ahmad): salutation = "Dear <last name>," - no Mr./Ms., on every email to customers and suppliers.
# Run as claudebot:  bash ~/ipsol-agent/setup11.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
grep -q "SALUTATION RULE" CLAUDE.md || cat >> CLAUDE.md <<'EOF'

## SALUTATION RULE (Ahmad, 1-Jan-2027; every email to customers and suppliers, every job)
- Start with 'Dear <last name>,' only: no Mr., Ms., Mrs., Sir, Madam or first name (e.g. 'Muhammad Hanzala' -> 'Dear Hanzala,', 'Riaz Ahmed Khanzada' -> 'Dear Khanzada,', 'Casper Schilperoort' -> 'Dear Schilperoort,').
- Take the name from the person's email signature or the Contact; use the family name as they write it. For Chinese names written family-name first (e.g. 'Wang Li' from a Chinese company), use the family name ('Dear Wang,').
- No person's name known (info@, sales@ mailboxes): 'Dear Sir/Madam,'.
EOF
sed -i "s|Dear Mr\./Ms\. <Name>,|Dear <last name>,|g; s|Start 'Dear Mr\./Ms\. <Name>,'|Start 'Dear <last name>,'|g" CLAUDE.md prompts/*.md
echo "rule: $(grep -c 'SALUTATION RULE' CLAUDE.md)  old Mr./Ms. left: $(grep -o 'Mr\./Ms\.' CLAUDE.md prompts/*.md | wc -l)"
echo SETUP11 OK
