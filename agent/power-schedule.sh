#!/bin/bash
# Load-shedding protection for the ERPNext server (run once as root):
#   sudo bash /home/frappe/frappe-bench/apps/ipsol_comms/agent/power-schedule.sh
# Every day: database backup at 3:45, 4:45 ... 9:45 PM, then clean shutdown at :55.
# Remove it again:  sudo rm /etc/cron.d/ipsol-power
set -e
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }

cat > /usr/local/bin/ipsol-backup.sh <<'EOF'
#!/bin/bash
# Database backup of erp.local (about 1-2 minutes). Logged to /var/log/ipsol-power.log
echo "$(date '+%F %T') backup start" >> /var/log/ipsol-power.log
flock /tmp/ipsol-backup.lock runuser -l frappe -c 'cd /home/frappe/frappe-bench && bench --site erp.local backup' >> /var/log/ipsol-power.log 2>&1 \
  && echo "$(date '+%F %T') backup OK" >> /var/log/ipsol-power.log \
  || echo "$(date '+%F %T') backup FAILED" >> /var/log/ipsol-power.log
EOF

cat > /usr/local/bin/ipsol-shutdown.sh <<'EOF'
#!/bin/bash
# Clean shutdown: wait for a running backup (max 5 min), stop ERPNext, stop the database, power off.
echo "$(date '+%F %T') shutdown: waiting for backup" >> /var/log/ipsol-power.log
flock -w 300 /tmp/ipsol-backup.lock true
supervisorctl stop all >> /var/log/ipsol-power.log 2>&1 || true
systemctl stop mariadb >> /var/log/ipsol-power.log 2>&1 || true
echo "$(date '+%F %T') shutdown now" >> /var/log/ipsol-power.log
sync
shutdown -h now
EOF
chmod 755 /usr/local/bin/ipsol-backup.sh /usr/local/bin/ipsol-shutdown.sh

cat > /etc/cron.d/ipsol-power <<'EOF'
# IPSOL load-shedding schedule (server local time)
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
45 15-21 * * * root /usr/local/bin/ipsol-backup.sh
55 15-21 * * * root /usr/local/bin/ipsol-shutdown.sh
EOF
chmod 644 /etc/cron.d/ipsol-power

echo "Server time: $(date '+%F %T %Z')"
timedatectl 2>/dev/null | grep -i "time zone" || true
echo "Installed: backup at 3:45 4:45 5:45 6:45 7:45 8:45 9:45 PM, shutdown at :55"
echo "Log: /var/log/ipsol-power.log   Remove: sudo rm /etc/cron.d/ipsol-power"
echo "POWER SCHEDULE OK"
