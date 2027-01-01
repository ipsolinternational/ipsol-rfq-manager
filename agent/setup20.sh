#!/bin/bash
# setup20: supplier sync talks to ERPNext locally (not through Cloudflare), retries, restarts catch-up.
# Run as claudebot:  bash /home/claudebot/ipsol-agent/setup20.sh
set -e
cd ~/ipsol-agent
SRC=/home/frappe/frappe-bench/apps/ipsol_comms/agent/finder/sync_erp.py
[ -r "$SRC" ] && cp "$SRC" finder/sync_erp.py
grep -q ERP_SYNC_URL finder/sync_erp.py || { echo "old sync_erp.py - copy the new one first"; exit 1; }

# stop a running catch-up started by us (old code)
pkill -u "$(id -u)" -f "finder/sync_erp.py run" && echo "stopped old catch-up" || true
sleep 2

# find a local ERPNext address that answers for site erp.local
LOCAL=""
for u in http://127.0.0.1:8000 http://127.0.0.1; do
  if curl -s -m 8 -H "Host: erp.local" "$u/api/method/ping" | grep -q pong; then LOCAL=$u; break; fi
done
if [ -n "$LOCAL" ]; then
  echo "local ERPNext: $LOCAL (Host erp.local)"
  ENV="ERP_SYNC_URL=$LOCAL ERP_SYNC_HOST=erp.local"
else
  echo "no local address answered - staying on https://erp.ipsol-intl.com (with retries)"
  ENV=""
fi

set -a; . ./.erp.env; set +a
echo "== test run (5) =="
env $ENV python3 -u finder/sync_erp.py run 5 | tail -6

LINE="7 * * * * cd ~/ipsol-agent && set -a && . ./.erp.env && set +a && flock -n /tmp/sync_erp.lock env $ENV python3 -u finder/sync_erp.py run 150 >> ~/ipsol-agent/logs/sync_erp.log 2>&1"
(crontab -l 2>/dev/null | grep -v sync_erp.py; echo "$LINE") | crontab -
echo "cron updated (hourly :07)"

# restart the one-time catch-up in the background
nohup flock -n /tmp/sync_erp.lock env $ENV python3 -u finder/sync_erp.py run 8000 >> logs/sync_erp.log 2>&1 &
echo "catch-up started (pid $!) - watch: tail -f ~/ipsol-agent/logs/sync_erp.log"
echo "SETUP20 OK"
