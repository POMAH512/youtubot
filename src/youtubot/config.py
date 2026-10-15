"""Configuration.

Everything is read from the environment with sensible defaults, so the same code
runs on the Linux server, inside Docker and locally on Windows.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent.parent


def _load_dotenv() -> None:
    """Minimal ``.env`` loader (no dependency): set defaults for unset keys."""
    for path in (Path.cwd() / ".env", PROJECT_ROOT / ".env"):
        if not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


_load_dotenv()


def _env(name: str, default: str = "") -> str:
    """Environment value, or ``default`` when unset/empty. Never ``None``."""
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _env_opt(name: str) -> str | None:
    """Environment value, or ``None`` when unset/empty."""
    value = os.environ.get(name)
    return value if value not in (None, "") else None


def _env_int(name: str, default: int) -> int:
    raw = _env_opt(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_list(name: str, default: tuple[str, ...]) -> list[str]:
    """Split an ``os.pathsep``-separated environment list value."""
    raw = _env_opt(name)
    if raw is None:
        return list(default)
    return [part.strip() for part in raw.split(os.pathsep) if part.strip()]


def _resolve_tool(env_name: str, bundled_name: str) -> str | None:
    """Explicit override, else a bundled binary, else ``None`` (use PATH)."""
    explicit = _env_opt(env_name)
    if explicit:
        return explicit
    names = [bundled_name]
    if os.name == "nt":
        names.append(f"{bundled_name}.exe")
    for name in names:
        bundled = PROJECT_ROOT / "ffmpeg" / name
        if bundled.exists():
            return str(bundled)
    return None


@dataclass(frozen=True)
class Settings:
    downloads_dir: Path
    music_dirs: tuple[Path, ...]
    web_channels_root: Path | None
    cookies_file: Path
    ffmpeg_location: str | None
    ffprobe_path: str
    cache_dir: Path
    botblock_flag: Path
    botblock_cooldown: int
    select_count: int
    max_duration: int
    fallback_queries: tuple[str, ...]
    request_filename: str = "request.txt"
    playlist_filename: str = "playlist.txt"
    known_filename: str = "known.txt"
    telegram_bot_token: str | None = None

    @property
    def excluded_files(self) -> frozenset[str]:
        return frozenset(
            {self.request_filename, self.playlist_filename, self.known_filename}
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    downloads = Path(
        _env("YOUTUBOT_DOWNLOADS_DIR", str(PROJECT_ROOT / "downloads"))
    ).expanduser()

    default_dirs = (str(downloads / "pi"), str(downloads / "pi-browser"))
    music_dirs = tuple(
        Path(p).expanduser() for p in _env_list("YOUTUBOT_MUSIC_DIRS", default_dirs)
    )

    web_root = Path(
        _env("YOUTUBOT_WEB_CHANNELS_ROOT", str(downloads / "web"))
    ).expanduser()

    return Settings(
        downloads_dir=downloads,
        music_dirs=music_dirs,
        web_channels_root=web_root,
        cookies_file=Path(
            _env("YTDLP_COOKIES", str(PROJECT_ROOT / "cookies.txt"))
        ).expanduser(),
        ffmpeg_location=_resolve_tool("YOUTUBOT_FFMPEG", "ffmpeg"),
        ffprobe_path=_resolve_tool("YOUTUBOT_FFPROBE", "ffprobe") or "ffprobe",
        cache_dir=Path(
            _env("YOUTUBOT_CACHE_DIR", str(PROJECT_ROOT / ".ytdlp-cache"))
        ).expanduser(),
        botblock_flag=Path(
            _env("YOUTUBOT_BOTBLOCK_FLAG", str(PROJECT_ROOT / ".ytdlp_blocked"))
        ).expanduser(),
        botblock_cooldown=_env_int("YOUTUBOT_BOTBLOCK_COOLDOWN", 1800),
        select_count=_env_int("YOUTUBOT_SELECT_COUNT", 6),
        max_duration=_env_int("YOUTUBOT_MAX_DURATION", 420),
        fallback_queries=tuple(_env_list("YOUTUBOT_FALLBACK_QUERIES", ("зомб занят",))),
        telegram_bot_token=_env_opt("TELEGRAM_BOT_TOKEN"),
    )
