#!/bin/sh
# yt-dlp rewrites its cookie jar (opens it for writing), so a read-only cookies
# mount fails. Copy it to a writable path and point YTDLP_COOKIES there.
set -eu

cookies="${YTDLP_COOKIES:-/app/cookies.txt}"
if [ -f "$cookies" ]; then
    cp "$cookies" /tmp/ytdlp-cookies.txt
    export YTDLP_COOKIES=/tmp/ytdlp-cookies.txt
fi

exec "$@"
