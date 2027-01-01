#!/bin/bash
# 1-Jan-2027 (Ahmad): salutation = "Dear Sir/Ma'am," on every email to customers and suppliers (no names).
# Run as claudebot:  bash ~/ipsol-agent/setup11.sh   (safe to run twice; replaces the earlier last-name rule)
set -e
cd ~/ipsol-agent
python3 - <<'PY'
import re
p = "CLAUDE.md"; s = open(p).read()
s = re.sub(r"\n## SALUTATION RULE \(Ahmad, 1-Jan-2027;.*?(?=\n## |\Z)", "", s, flags=re.S)
s += """
## SALUTATION RULE (Ahmad, 1-Jan-2027; every email to customers and suppliers, every job)
- Always start with exactly 'Dear Sir/Ma'am,' - never a person's name, Mr., Ms., Mrs. or first/last name.
"""
open(p, "w").write(s)
PY
sed -i "s|Dear Mr\./Ms\. <Name>,|Dear Sir/Ma'am,|g; s|Dear <last name>,|Dear Sir/Ma'am,|g; s|Start 'Dear Mr\./Ms\. <Name>,'|Start 'Dear Sir/Ma'\"'\"'am,'|g" CLAUDE.md prompts/*.md
echo "rule: $(grep -c 'SALUTATION RULE' CLAUDE.md)  names left: $(grep -oE 'Mr\./Ms\.|Dear <last name>' CLAUDE.md prompts/*.md | wc -l)"
echo SETUP11 OK
