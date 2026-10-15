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
| **`/var/log/auth.log`** | SSH brute-force attempts (bots guess passwords) | **root**: fail2ban (longer bans + recidive) + daily, size-capped rotation |
| **Docker images / build cache** | every weekly rebuild adds layers | `deploy/update.sh` + `deploy/disk-guard.sh` prune |
| **`downloads/`** | waves accumulate in idle channels | `deploy/disk-guard.sh` TTL (default 30 d) |

`deploy/disk-guard.sh` (daily cron) handles the last two automatically. The
first two need a one-time **root** setup.

### One-time root setup

Two idempotent scripts (run once as root):

```bash
sudo sh /home/Roman/youtubot/deploy/root-setup.sh        # cap the journal + app-log rotation
sudo sh /home/Roman/youtubot/deploy/root-setup-logs.sh   # fail2ban + daily size-capped /var/log rotation
```

`root-setup.sh`:
- writes `/etc/systemd/journald.conf.d/size.conf` (`SystemMaxUse=200M`,
  `SystemKeepFree=500M`, `MaxRetentionSec=2week`), restarts journald and vacuums it
  (the single biggest win: the journal was ~1 GB and unbounded);
- installs `/etc/logrotate.d/youtubot` for the cron redirect logs.

`root-setup-logs.sh` (password login is **kept enabled** — access from many machines):
- `/etc/fail2ban/jail.d/youtubot.local`: `sshd` `bantime 1h → 1d`, plus a `recidive`
  jail (repeat offenders banned for a week across all ports);
- rewrites `/etc/logrotate.d/rsyslog` to `daily` + `rotate 5` + `maxsize 50M`
  (backup: `/etc/logrotate.d/rsyslog.youtubot.bak`), so `/var/log` cannot blow up again;
- trims the current oversized `auth.log` / `syslog` / `btmp`.

Unban a mistaken ban: `fail2ban-client set sshd unbanip <IP>`.

### SSH hardening (applied)

`deploy/sshd-hardening.conf` sets `PermitRootLogin prohibit-password` — root logs
in by **key only**, while normal users keep password login (so day-to-day access
from any machine is unchanged). Install as root:

```bash
install -m 644 deploy/sshd-hardening.conf /etc/ssh/sshd_config.d/99-hardening.conf
sshd -t && systemctl reload ssh
```

To get a root shell afterwards: log in as a normal user and `su -` (the root
password still works over `su`), or add your own key to
`/root/.ssh/authorized_keys`.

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
