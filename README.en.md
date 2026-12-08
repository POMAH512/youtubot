# youtubot

**English** | [Русский](README.md)

[![CI](https://github.com/POMAH512/youtubot/actions/workflows/ci.yml/badge.svg)](https://github.com/POMAH512/youtubot/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-blue.svg)](pyproject.toml)
[![coverage](https://img.shields.io/badge/coverage-%E2%89%A580%25-brightgreen.svg)](https://github.com/POMAH512/youtubot/actions/workflows/ci.yml)

YouTube music search/download **core** with two thin front-ends:

| Component | Entry point | What it does |
|-----------|-------------|--------------|
| **worker** | `youtubot-worker` | Watches channel folders for a `request.txt`, builds a wave from a YouTube Mix, writes `playlist.txt` and downloads the missing tracks as Opus/`.ogg` (radio worker). |
| **bot** | `youtubot-bot` | Telegram adapter: answers a query with a choice of tracks (inline buttons, per-user queues, covers). |
| **cli** | `youtubot` | One-shot: search and download N tracks to a folder. |

The core (`config`, `library`, `search`, `download`, `urls`) has **no Telegram
dependency** - the bot is a thin adapter on top of it.

## Architecture

```
                  ┌─────────────┐   request.txt    ┌────────────┐
  Telegram user ──►│  bot (adapter)│──────────────►│            │
                  └─────────────┘                 │   worker   │──► playlist.txt
   web UI      ────────────────── request.txt ──►│            │──► *.ogg (Opus)
                                                  └────────────┘   + known.txt
                                                       │
                                        core: search / download / library
```

The worker contract is intentionally file-based: **anything** that drops a
`request.txt` with a query into a music folder gets a wave of tracks - a bot, a
web UI or a script, all decoupled from the download logic.

## Quickstart

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[bot,dev]"     # omit ",bot" if you only need the worker
cp .env.example .env            # fill in TELEGRAM_BOT_TOKEN etc.
```

Requires **ffmpeg** and, for yt-dlp's YouTube signature solving, **deno** on
`PATH` (both are installed in the Docker image). The `yt-dlp-ejs` package is
pulled in as a dependency and provides the JS signature solving.

### Configuration (environment)

Where each secret must live and how to obtain it - see [`SECRETS.md`](SECRETS.md).

| Variable | Default | Meaning |
|----------|---------|---------|
| `TELEGRAM_BOT_TOKEN` | - | Bot token (bot only). Keep in `.env`, never in git. |
| `YOUTUBOT_DOWNLOADS_DIR` | `./downloads` | Download root. |
| `YOUTUBOT_MUSIC_DIRS` | `./downloads/pi:./downloads/pi-browser` | Folders scanned for `request.txt` (`os.pathsep`-separated). |
| `YOUTUBOT_WEB_CHANNELS_ROOT` | `./downloads/web` | Per-user channels auto-discovered as subfolders. |
| `YTDLP_COOKIES` | `./cookies.txt` | yt-dlp cookies file. |
| `YOUTUBOT_FALLBACK_QUERIES` | `зомб занят` | Tried in order when the query yields nothing. |
| `YOUTUBOT_SELECT_COUNT` | `6` | Tracks per wave (first + N-1 random). |
| `YOUTUBOT_MAX_DURATION` | `420` | Max single-track duration (s). |
| `YOUTUBOT_BOTBLOCK_COOLDOWN` | `1800` | Cooldown after a YouTube bot-check (s). |
| `YOUTUBOT_FFMPEG` / `YOUTUBOT_FFPROBE` | `ffmpeg`/`ffprobe` | Tool overrides. |

## Usage

```bash
# one-shot download
youtubot "Егор Летов" -n 6 -o ./out

# worker (watch folders)
youtubot-worker

# telegram bot
youtubot-bot
```

Worker contract per music folder:

- `request.txt` - input: the search query.
- `playlist.txt` - output: the wave manifest - one **real base name** of a
  downloaded file per line (no extension). Titles are normalised conservatively
  (`normalize_title`: letters+digits+spaces, bracket groups dropped only when
  wholly noise); the rule must stay byte-identical with the Pi client.
- `known.txt` - the local library; matching tracks are not re-downloaded.
- `*.ogg` - downloaded tracks (Opus).

Full protocol spec: [`docs/CONTRACT.md`](docs/CONTRACT.md) (atomic request writes,
error-manifest format, deletion rules, dedup).

## Docker

```bash
cp .env.example .env
docker compose up --build -d
```

Two services (`worker`, `bot`) from one image. `downloads/` is a bind mount and
`cookies.txt` a read-only mount; secrets stay out of the image.

## Testing

```bash
pip install -e ".[bot,dev]"
pytest --cov=youtubot --cov-report=term-missing
```

Core coverage is ≥80% (enforced in CI). Tests never touch the network or spawn
real processes: `yt-dlp`, `ffmpeg` and Telegram are mocked.

## Development

```bash
make install   # editable install + dev tooling
make lint      # ruff check + ruff format --check
make fmt       # auto-format
make test      # pytest
make cov       # pytest + coverage (80% floor)
```

### Conventions

- **Atomic commits**: one logical change per commit.
- The body explains **why**, not what: a short imperative subject, then the reason.

## Disclaimer

Personal-use project. Downloading content from YouTube may violate YouTube's
Terms of Service; use it only for content you have the right to download, at
your own responsibility. No YouTube content is bundled with this repository.
`yt-dlp` is used as a third-party dependency (Unlicense).

## License

MIT - see `LICENSE`.
