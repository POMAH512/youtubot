"""Слой загрузки: yt-dlp скачивает аудио, ffmpeg переупаковывает в Opus/ogg.

Также предоставляет кулдаун против bot-check YouTube и небольшой хелпер
метаданных ffprobe, используемый адаптером Telegram.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import random
import subprocess
import sys
import time
from pathlib import Path

from .config import Settings, get_settings

log = logging.getLogger(__name__)

_BOT_MARKERS = (
    "sign in to confirm",
    "not a bot",
    "login_required",
    "confirm you're not a bot",
)
_AUDIO_EXTS = (".opus", ".ogg", ".webm", ".m4a")
#: Клиенты плеера yt-dlp, перебираемые по порядку (обход anti-bot).
_CLIENTS = ("mweb,default", "android_vr,web_embedded,default")


def _ytdlp_prefix() -> list[str]:
    return [sys.executable, "-m", "yt_dlp"]


def _ffmpeg_args(settings: Settings) -> list[str]:
    """Передаём --ffmpeg-location, только если есть явный/встроенный бинарник.

    yt-dlp трактует это значение как *путь*, поэтому голое имя ``ffmpeg``
    неверно; без него yt-dlp ищет ffmpeg/ffprobe в PATH.
    """
    if settings.ffmpeg_location:
        return ["--ffmpeg-location", settings.ffmpeg_location]
    return []


def _bot_blocked(stderr_text: str) -> bool:
    low = (stderr_text or "").lower()
    return any(marker in low for marker in _BOT_MARKERS)


def cooldown_active(settings: Settings) -> bool:
    flag = settings.botblock_flag
    try:
        return flag.exists() and (time.time() - flag.stat().st_mtime) < settings.botblock_cooldown
    except OSError:
        return False


def mark_bot_block(settings: Settings) -> None:
    with contextlib.suppress(OSError):
        settings.botblock_flag.write_text(str(int(time.time())), encoding="utf-8")


def clear_bot_block(settings: Settings) -> None:
    with contextlib.suppress(OSError):
        settings.botblock_flag.unlink()


def get_metadata(file_path: str | Path, settings: Settings | None = None) -> dict:
    """Возвращает ffprobe JSON для аудиофайла (пустой dict при ошибке)."""
    settings = settings or get_settings()
    cmd = [
        settings.ffprobe_path,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return json.loads(result.stdout or "{}")
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("ffprobe failed for %s: %s", file_path, exc)
        return {}


async def download_thumbnail(
    track_url: str, output_path: str | Path, settings: Settings | None = None
) -> str | None:
    """Скачивает миниатюру видео как jpg (запасной вариант, если нет обложки)."""
    settings = settings or get_settings()
    cmd = _ytdlp_prefix() + [
        "--skip-download",
        "--write-thumbnail",
        "--convert-thumbnails",
        "jpg",
        "--no-playlist",
        "--extractor-args",
        "youtube:player_client=mweb,default",
        "--encoding",
        "utf-8",
        "-4",
        "--cache-dir",
        str(settings.cache_dir),
        "-o",
        str(Path(output_path) / "thumbnail"),
    ]
    cmd += _ffmpeg_args(settings)
    if settings.cookies_file and settings.cookies_file.is_file():
        cmd += ["--cookies", str(settings.cookies_file)]
    cmd.append(track_url)

    try:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
        )
        await process.communicate()
    except OSError as exc:
        log.warning("download_thumbnail failed: %s", exc)
        return None

    for ext in (".jpg", ".webp", ".png"):
        candidate = Path(output_path) / f"thumbnail{ext}"
        if candidate.exists():
            return str(candidate)
    return None


async def download_and_convert(
    dest_dir: str | Path, track_url: str, settings: Settings | None = None
) -> str | None:
    """Скачивает трек как Opus/ogg в ``dest_dir``; возвращает путь к файлу."""
    settings = settings or get_settings()
    if cooldown_active(settings):
        log.info("skip %s: bot-check cooldown active", track_url)
        return None

    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        settings.cache_dir.mkdir(parents=True, exist_ok=True)
    output_template = str(dest / "%(title)s.%(ext)s")

    cmd = _ytdlp_prefix() + [
        "-x",
        "--audio-format",
        "opus",
        "-f",
        "251",
        "--embed-metadata",
        "--no-playlist",
        "--encoding",
        "utf-8",
        "--write-thumbnail",
        "--convert-thumbnails",
        "jpg",
        "--cache-dir",
        str(settings.cache_dir),
        "-4",
        "--sleep-requests",
        "1",
        "--sleep-interval",
        "3",
        "--max-sleep-interval",
        "8",
        "--extractor-retries",
        "3",
        "--retry-sleep",
        "extractor:exp=5:120",
        "--print",
        "after_move:filepath",
        "-o",
        output_template,
    ]
    cmd += _ffmpeg_args(settings)
    have_cookies = bool(settings.cookies_file and settings.cookies_file.is_file())
    if have_cookies:
        cmd += ["--cookies", str(settings.cookies_file)]

    stdout = b""
    started = time.time()
    for i, client in enumerate(_CLIENTS):
        run_cmd = cmd + [
            "--extractor-args",
            f"youtube:player_client={client}",
            track_url,
        ]
        log.info(
            "download %s (client=%s, cookies=%s)",
            track_url,
            client,
            "yes" if have_cookies else "no",
        )
        try:
            process = await asyncio.create_subprocess_exec(
                *run_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
            )
            stdout, stderr = await process.communicate()
        except OSError as exc:
            log.warning("download spawn failed: %s", exc)
            return None

        if process.returncode == 0:
            clear_bot_block(settings)
            break

        err_text = stderr.decode("utf-8", errors="replace")
        if _bot_blocked(err_text):
            if i < len(_CLIENTS) - 1:
                log.warning("YouTube bot-check - trying alternative client")
                await asyncio.sleep(random.uniform(3, 7))
                continue
            log.error("YouTube bot-check: enabling cooldown")
            mark_bot_block(settings)
            return None

        log.warning("download error: %s", err_text[-400:])
        if i < len(_CLIENTS) - 1:
            await asyncio.sleep(random.uniform(3, 7))
            continue
        return None

    file_path = _extract_audio_path(stdout, dest, since=started)
    if file_path is None:
        return None

    file_path = _ensure_ogg(file_path)
    return file_path


def _extract_audio_path(stdout: bytes, dest: Path, since: float | None = None) -> str | None:
    raw = stdout.decode("utf-8", errors="replace").strip()
    candidates = [
        line.strip() for line in raw.splitlines() if line.strip().lower().endswith(_AUDIO_EXTS)
    ]
    file_path = candidates[-1] if candidates else (raw.splitlines() or [""])[-1].strip()

    if not file_path or not Path(file_path).exists():
        # Запасной вариант: самый свежий аудиофайл в папке назначения, но только
        # записанный в ходе этой загрузки (чтобы не взять существовавший ранее).
        cutoff = (since - 2) if since is not None else 0.0
        found = sorted(
            (
                p
                for p in dest.iterdir()
                if p.is_file()
                and p.name.lower().endswith(_AUDIO_EXTS)
                and p.stat().st_mtime >= cutoff
            ),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not found:
            log.warning("download finished but no audio file found in %s", dest)
            return None
        return str(found[0])
    return file_path


def _ensure_ogg(file_path: str) -> str:
    if file_path.endswith(".ogg"):
        return file_path
    new_path = file_path.rsplit(".", 1)[0] + ".ogg"
    try:
        # os.replace перезаписывает цель атомарно на всех платформах, тогда как
        # os.rename на Windows падает, если .ogg уже существует.
        os.replace(file_path, new_path)
    except OSError as exc:
        log.warning("rename to .ogg failed: %s", exc)
        return file_path
    return new_path
