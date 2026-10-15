#!/bin/sh
# ROOT: bound SSH/auth log growth WITHOUT disabling password login.
#
#   sudo sh /home/Roman/youtubot/deploy/root-setup-logs.sh
#
# 1) Tighten fail2ban: longer bans + a "recidive" jail for repeat offenders.
# 2) Rotate /var/log daily with a hard size cap so it can never blow up again.
# 3) Trim the current oversized logs.
#
# Password login is intentionally left enabled (access from many machines).
set -eu

if [ "$(id -u)" -ne 0 ]; then
    echo "run as root: sudo sh deploy/root-setup-logs.sh" >&2
    exit 1
fi

cd "$(dirname "$0")"

echo "[logs] tightening fail2ban (longer bans + recidive)"
cat >/etc/fail2ban/jail.d/youtubot.local <<'EOF'
# Managed by youtubot deploy/root-setup-logs.sh
[sshd]
enabled = true
maxretry = 5
findtime = 10m
bantime = 1d

[recidive]
enabled = true
logpath = /var/log/fail2ban.log
banaction = %(banaction_allports)s
bantime = 1w
findtime = 1d
maxretry = 5
EOF
if fail2ban-client -t >/dev/null 2>&1; then
    systemctl restart fail2ban
    echo "[logs] fail2ban restarted"
else
    echo "[logs] WARNING: fail2ban config test failed; not restarting" >&2
fi

echo "[logs] daily, size-capped rotation for /var/log"
if [ ! -f /etc/logrotate.d/rsyslog.youtubot.bak ]; then
    cp /etc/logrotate.d/rsyslog /etc/logrotate.d/rsyslog.youtubot.bak
fi
cat >/etc/logrotate.d/rsyslog <<'EOF'
/var/log/syslog
/var/log/mail.info
/var/log/mail.warn
/var/log/mail.err
/var/log/mail.log
/var/log/daemon.log
/var/log/kern.log
/var/log/auth.log
/var/log/user.log
/var/log/lpr.log
/var/log/cron.log
/var/log/debug
/var/log/messages
{
	daily
	rotate 5
	maxsize 50M
	missingok
	notifempty
	compress
	delaycompress
	sharedscripts
	postrotate
		/usr/lib/rsyslog/rsyslog-rotate
	endscript
}
EOF

echo "[logs] trimming current oversized logs"
truncate -s 0 /var/log/auth.log /var/log/auth.log.1 /var/log/syslog /var/log/syslog.1 /var/log/btmp 2>/dev/null || true
rm -f /var/log/auth.log.2.gz /var/log/syslog.2.gz 2>/dev/null || true

echo "[logs] done"
df -h / | tail -n 1
fail2ban-client status sshd 2>/dev/null | head -n 12 || true
