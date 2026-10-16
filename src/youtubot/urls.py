"""Небольшие хелперы для URL без зависимостей (вынесены отдельно ради тестируемости)."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlparse


def get_youtube_mix_playlist(track_url: str) -> str:
    """Строит URL YouTube-Mix для трека."""
    parsed = urlparse(track_url)
    video_id = parse_qs(parsed.query).get("v", [None])[0]
    if not video_id:
        video_id = parsed.path.split("/")[-1]
    return f"https://www.youtube.com/watch?v={video_id}&list=RD{video_id}"


def video_candidates(entries: Any) -> list[tuple[str, str]]:
    """Возвращает ``(url, title)`` для каждой записи — реального видео, по порядку.

    ``ytsearch`` может вернуть канал или плейлист; из них нельзя сделать Mix,
    поэтому пропускаем их (у каналов id из 24 символов, начинающийся с ``UC``,
    id видео — 11 символов).
    """
    candidates: list[tuple[str, str]] = []
    for entry in entries or []:
        if not entry:
            continue
        video_id = entry.get("id")
        if not video_id:
            continue
        url = entry.get("url") or ""
        if "watch?v=" in url or (len(video_id) == 11 and not video_id.startswith("UC")):
            candidates.append(
                (url or f"https://www.youtube.com/watch?v={video_id}", entry.get("title"))
            )
    return candidates


def pick_video(entries: Any) -> tuple[str | None, str | None]:
    """Возвращает ``(url, title)`` первой записи, которая является реальным видео."""
    candidates = video_candidates(entries)
    return candidates[0] if candidates else (None, None)
