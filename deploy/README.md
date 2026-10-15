# Deployment & operations (youtubot)

Production runs on a single VPS as a Docker Compose stack: one image,
two services (`worker`, `bot`). Code lives in `~/youtubot` (a plain copy, not a
git checkout); the image is rebuilt from `src/`.

## Install / update

```bash
# from the repo root on the server
docker compose up -d --build
docker compose logs -f worker
```

Weekly refresh (fresh base + fresh yt-dlp) via cron:

```bash
crontab /home/Roman/youtubot/deploy/crontab.example
```

## Disk hygiene — what grows and how it is bounded

This box is small (10 GB root). Left alone, four things creep up:

| Source | Why it grows | Bound |
|--------|--------------|-------|
| **systemd journal** (`/var/log/journal`) | `journald.conf` has no size cap → unbounded | **root**: `SystemMaxUse` (below) |
| **`/var/log/auth.log`** | SSH brute-force attempts (bots guess passwords) | **root**: sshd hardening + logrotate |
| **Docker images / build cache** | every weekly rebuild adds layers | `deploy/update.sh` + `deploy/disk-guard.sh` prune |
| **`downloads/`** | waves accumulate in idle channels | `deploy/disk-guard.sh` TTL (default 30 d) |

`deploy/disk-guard.sh` (daily cron) handles the last two automatically. The
first two need a one-time **root** setup.

### One-time root setup

```bash
# 1) Cap the journal (biggest single win).
mkdir -p /etc/systemd/journald.conf.d
cat >/etc/systemd/journald.conf.d/size.conf <<'EOF'
[Journal]
SystemMaxUse=200M
SystemKeepFree=500M
MaxRetentionSec=2week
EOF
systemctl restart systemd-journald
journalctl --vacuum-size=200M

# 2) Rotate auth.log/syslog more aggressively (they hit 120–160 MB between weekly runs).
#    In /etc/logrotate.d/rsyslog set:  weekly -> daily,  rotate 4 -> rotate 7, add  maxsize 50M

# 3) Install the app-log rotation.
cp /home/Roman/youtubot/deploy/logrotate-youtubot /etc/logrotate.d/youtubot

# 4) SSH hardening — the real fix for the auth.log flood.
#    (Keep key access working first! Then:)
#      PermitRootLogin prohibit-password
#      PasswordAuthentication no
systemctl restart ssh
```

### Routine checks

```bash
df -h /
docker system df
journalctl --disk-usage
du -sh /var/log /home/Roman/youtubot/downloads
```

## Crontab (see `deploy/crontab.example`)

```
0 4 * * 1  update.sh      # weekly yt-dlp refresh
30 3 * * *  disk-guard.sh  # daily disk hygiene
```

## Notes

- `user: "1000:1000"` in compose keeps bind-mounted host folders writable.
- `cookies.txt` is mounted read-only; the entrypoint copies it to a writable
  path because yt-dlp rewrites the cookiejar.
- Do **not** use `docker-compose` v1 (breaks on recreate with
  `KeyError: 'ContainerConfig'`); use the Compose v2 plugin.
