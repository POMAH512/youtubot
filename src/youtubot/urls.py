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
    """Return ``(url, title)`` for every entry that is an actual video, in order.

    ``ytsearch`` can return channels or playlists; those cannot be turned into a
    Mix, so skip them (channels have 24-char ids starting ``UC``, video ids are
    11 chars).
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
    """Return ``(url, title)`` of the first entry that is an actual video."""
    candidates = video_candidates(entries)
    return candidates[0] if candidates else (None, None)
