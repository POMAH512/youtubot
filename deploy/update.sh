#!/bin/sh
# Weekly yt-dlp refresh.
#
# Rebuilds the image with a fresh base and a fresh yt-dlp (the CACHEBUST arg
# invalidates the pip layer) and recreates the services. Intended to run from
# cron, e.g.:  0 4 * * 1  /home/Roman/youtubot/deploy/update.sh >> update.log 2>&1
set -eu

cd "$(dirname "$0")/.."

echo "[update] $(date -Is) rebuilding youtubot image"
docker compose build --pull --build-arg "CACHEBUST=$(date +%s)"
docker compose up -d
docker image prune -f >/dev/null 2>&1 || true
docker builder prune -f >/dev/null 2>&1 || true
echo "[update] $(date -Is) done"
