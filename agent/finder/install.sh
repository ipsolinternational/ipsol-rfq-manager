#!/bin/bash
# Run as claudebot: bash ~/ipsol-agent/finder/install.sh
set -e
cd ~/ipsol-agent/finder
chmod +x supplier_finder.py find_suppliers.py
python3 supplier_finder.py import | tail -5
python3 supplier_finder.py run 20
(crontab -l 2>/dev/null | grep -v supplier_finder; echo "*/10 * * * * cd ~/ipsol-agent/finder && flock -n /tmp/finder.lock python3 supplier_finder.py run 200 >> ~/ipsol-agent/logs/finder.log 2>&1") | crontab -
cd ~/ipsol-agent && python3 - <<'PY'
p="prompts/rfq.md";s=open(p).read()
if "find_suppliers" not in s:
    s=s.replace("One email per supplier.","One email per supplier. Also use the local verified database: python3 finder/find_suppliers.py '<supplier group or product keyword>' '<country | China | Europe | USA | Japan>' 200 (CSV with the company's own published email and the page it is on). For a company not yet in ERPNext, create Supplier (supplier_group, country, website, custom_ipsol_capability_notes 'Source: website <email_page>') and a Contact with that email (check duplicates by name and email domain first), then invite it.",1)
    open(p,"w").write(s)
PY
grep -c find_suppliers prompts/rfq.md; crontab -l | grep finder
