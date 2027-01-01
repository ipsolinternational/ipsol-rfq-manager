#!/bin/bash
# setup19: every hour, add verified finder suppliers to ERPNext with primary + secondary groups.
# Run as claudebot:  bash /home/claudebot/ipsol-agent/setup19.sh
set -e
cd ~/ipsol-agent
SRC=/home/frappe/frappe-bench/apps/ipsol_comms/agent/finder/sync_erp.py
[ -f finder/sync_erp.py ] || true
if [ -r "$SRC" ]; then cp "$SRC" finder/sync_erp.py; fi
[ -f finder/sync_erp.py ] || { echo "sync_erp.py missing - copy it first (see instructions)"; exit 1; }
chmod +x finder/sync_erp.py
mkdir -p logs
set -a; . ./.erp.env; set +a
echo "== dry run (nothing changed) =="
python3 finder/sync_erp.py dry 10 | tail -12
echo "== first real run (up to 50) =="
python3 finder/sync_erp.py run 50 | tail -15
# hourly at :07, after the finder has checked more websites
LINE='7 * * * * cd ~/ipsol-agent && set -a && . ./.erp.env && set +a && flock -n /tmp/sync_erp.lock python3 finder/sync_erp.py run 150 >> ~/ipsol-agent/logs/sync_erp.log 2>&1'
(crontab -l 2>/dev/null | grep -v sync_erp.py; echo "$LINE") | crontab -
crontab -l | grep sync_erp >/dev/null && echo "cron: hourly at :07 installed"
python3 finder/sync_erp.py stats
echo "SETUP19 OK"
