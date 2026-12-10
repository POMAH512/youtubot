FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    DENO_INSTALL=/usr/local

# ffmpeg for opus remuxing; curl/unzip for the deno installer.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates curl unzip \
 && rm -rf /var/lib/apt/lists/*

# deno: JS runtime used by yt-dlp for YouTube signature solving.
RUN curl -fsSL https://deno.land/install.sh | sh

WORKDIR /app
COPY pyproject.toml README.md cover.jpg ./
COPY src ./src
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
# CACHEBUST: bump it to force a fresh yt-dlp install on rebuild (see deploy/update.sh).
ARG CACHEBUST=0
# Editable install keeps PROJECT_ROOT = /app, so cover.jpg and runtime paths resolve.
RUN pip install -e ".[bot]" && chmod +x /usr/local/bin/docker-entrypoint.sh

# Runtime state lives under the (bind-mounted, host-uid-owned) downloads dir.
ENV YOUTUBOT_CACHE_DIR=/app/downloads/.ytdlp-cache \
    YOUTUBOT_BOTBLOCK_FLAG=/app/downloads/.ytdlp_blocked

# Run as an unprivileged user by default. Override with `user:` in compose so
# bind-mounted host folders stay writable (match the host uid, e.g. 1000).
RUN useradd --create-home --uid 10001 app && chown -R app:app /app
USER app

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["youtubot-worker"]
