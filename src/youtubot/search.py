"""Поиск на YouTube и извлечение плейлиста (через yt-dlp)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, cast

import yt_dlp

from .urls import get_youtube_mix_playlist, pick_video, video_candidates

log = logging.getLogger(__name__)

__all__ = [
    "get_playlist",
    "get_track_candidates",
    "get_track_info",
    "get_youtube_mix_playlist",
]


async def get_track_info(query: str) -> tuple[str | None, str | None]:
    """Возвращает ``(video_url, title)`` для лучшего совпадения или ``(None, None)``.

    Перебирает несколько кандидатов и пропускает каналы/плейлисты, чтобы
    запросы, у которых лучший результат не видео (например, имя исполнителя
    или канала), всё же разрешались.
    """

    def _run() -> tuple[str | None, str | None]:
        opts = {
            "quiet": True,
            "extract_flat": True,
            "skip_download": True,
            "noplaylist": True,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:  # type: ignore[arg-type]
                info = ydl.extract_info(f"ytsearch5:{query}", download=False)
        except Exception as exc:  # noqa: BLE001
            log.warning("get_track_info(%r) failed: %s", query, exc)
            return None, None
        return pick_video(_entries(info))

    return await asyncio.to_thread(_run)


def _entries(info: Any) -> list[dict]:
    entries = cast(list, (info or {}).get("entries") or [])
    return [entry for entry in entries if entry]


async def get_track_candidates(query: str, limit: int = 3) -> list[tuple[str, str]]:
    """Return up to ``limit`` ``(video_url, title)`` candidates for ``query``.

    Unlike :func:`get_track_info` (which returns only the top video), this keeps
    the following real-video hits so callers can fall back to the next one when
    the first one's Mix is empty.
    """

    def _run() -> list[tuple[str, str]]:
        opts = {
            "quiet": True,
            "extract_flat": True,
            "skip_download": True,
            "noplaylist": True,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:  # type: ignore[arg-type]
                info = ydl.extract_info(f"ytsearch5:{query}", download=False)
        except Exception as exc:  # noqa: BLE001
            log.warning("get_track_candidates(%r) failed: %s", query, exc)
            return []
        return video_candidates(_entries(info))[:limit]

    return await asyncio.to_thread(_run)


async def get_playlist(mix_url: str, limit: int = 30, max_duration: int = 420) -> list[dict]:
    """Возвращает до ``limit`` треков из микса, пропуская длинные записи."""

    def _run() -> list[dict]:
        tracks: list[dict] = []
        seen: set[str] = set()
        window = 50
        offset = 0
        while len(tracks) < limit and offset < limit * 3:
            opts = {
                "format": "bestaudio/best",
                "extract_flat": True,
                "quiet": True,
                "socket_timeout": 10,
                "retries": 3,
                "playliststart": offset + 1,
                "playlistend": offset + window,
            }
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:  # type: ignore[arg-type]
                    info = ydl.extract_info(mix_url, download=False)
            except Exception as exc:  # noqa: BLE001
                log.warning("get_playlist(%s) failed: %s", mix_url, exc)
                break

            entries = _entries(info)
            if not entries:
                break

            for entry in entries:
                video_id = entry.get("id")
                if not video_id or video_id in seen:
                    continue
                seen.add(video_id)
                duration = entry.get("duration") or 0
                if duration > max_duration:
                    continue
                tracks.append(
                    {
                        "title": entry.get("title", "Без названия"),
                        "url": f"https://www.youtube.com/watch?v={video_id}",
                        "duration": f"{duration // 60}:{duration % 60:02d}",
                        "id": video_id,
                    }
                )
                if len(tracks) >= limit:
                    break

            if len(entries) < window:
                break
            offset += window

        return tracks

    return await asyncio.to_thread(_run)
