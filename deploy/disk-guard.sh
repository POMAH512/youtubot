#!/bin/sh
# Daily disk hygiene guard (runs as the app user, no root needed).
#
# 1) Reclaims Docker space (dangling images + build cache).
# 2) Deletes stale downloaded media from inactive channels (older than TTL).
# 3) Warns when the root filesystem drops below a free-space threshold.
#
# It does NOT touch the systemd journal or /var/log — those need root; see
# deploy/README.md for the one-time root setup.
#
# Env overrides:
#   YOUTUBOT_MEDIA_TTL_DAYS      media age (days) before deletion   (default 30)
#   YOUTUBOT_DISK_MIN_FREE_PCT   warn below this free percentage    (default 15)
#
# Install from cron, e.g.:
#   30 3 * * * /home/Roman/youtubot/deploy/disk-guard.sh >> /home/Roman/youtubot/disk-guard.log 2>&1
set -eu

cd "$(dirname "$0")/.."

TTL_DAYS="${YOUTUBOT_MEDIA_TTL_DAYS:-30}"
THRESHOLD="${YOUTUBOT_DISK_MIN_FREE_PCT:-15}"

echo "[disk-guard] $(date -Is) start (ttl=${TTL_DAYS}d, min_free=${THRESHOLD}%)"

# 1) Docker housekeeping (safe: only unused/dangling objects).
docker image prune -f >/dev/null 2>&1 || true
docker builder prune -f >/dev/null 2>&1 || true

# 2) Stale media in channel folders. Never touch the contract files
#    (request.txt / playlist.txt / known.txt) or anything not media.
if [ -d downloads ]; then
    find downloads -type f \
        \( -name '*.ogg' -o -name '*.opus' -o -name '*.webm' -o -name '*.m4a' \
           -o -name '*.mp3' -o -name '*.jpg' -o -name '*.jpeg' -o -name '*.webp' \
           -o -name '*.png' \) \
        -mtime "+${TTL_DAYS}" -print -delete || true
fi

# 3) Free-space check.
avail=$(df -Pk / | awk 'NR==2 {print $4}')
total=$(df -Pk / | awk 'NR==2 {print $2}')
free_pct=$(( avail * 100 / total ))
if [ "$free_pct" -lt "$THRESHOLD" ]; then
    echo "[disk-guard] WARNING: only ${free_pct}% free on / (threshold ${THRESHOLD}%)"
fi
echo "[disk-guard] $(date -Is) done (${free_pct}% free)"
