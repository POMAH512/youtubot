#!/bin/sh
# One-time ROOT setup for the youtubot VPS: bound the things that grow unbounded.
#
#   sudo sh /home/Roman/youtubot/deploy/root-setup.sh
#
# Idempotent. Does NOT touch sshd (that can lock you out) — it prints the hint.
set -eu

if [ "$(id -u)" -ne 0 ]; then
    echo "run as root: sudo sh deploy/root-setup.sh" >&2
    exit 1
fi

cd "$(dirname "$0")"

echo "[root-setup] capping systemd journal (was unbounded)"
mkdir -p /etc/systemd/journald.conf.d
cat >/etc/systemd/journald.conf.d/size.conf <<'EOF'
[Journal]
SystemMaxUse=200M
SystemKeepFree=500M
MaxRetentionSec=2week
EOF
systemctl restart systemd-journald
journalctl --vacuum-size=200M

echo "[root-setup] installing app-log rotation"
if [ -f logrotate-youtubot ]; then
    cp logrotate-youtubot /etc/logrotate.d/youtubot
fi

echo "[root-setup] done"
echo
echo "Manual step (recommended, do it carefully to avoid lockout):"
echo "  In /etc/ssh/sshd_config:"
echo "    PermitRootLogin prohibit-password"
echo "    PasswordAuthentication no        # only once key access works for ALL users"
echo "  then:  systemctl restart ssh"
echo
df -h / | tail -n 1
journalctl --disk-usage
