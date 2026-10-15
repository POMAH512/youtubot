"""Filesystem worker.

Watches channel folders for a ``request.txt`` file, builds a wave of tracks from
a YouTube Mix, writes the wave manifest to ``playlist.txt`` and downloads the
tracks that are not yet in the local library (``known.txt``).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
from pathlib import Path

from .config import Settings, get_settings
from .download import download_and_convert
from .library import format_manifest, is_known, load_known_titles
from .search import get_playlist, get_track_info, get_youtube_mix_playlist

log = logging.getLogger(__name__)

_MEDIA_SUFFIXES = frozenset(
    {".ogg", ".opus", ".webm", ".m4a", ".mp3", ".jpg", ".webp", ".png"}
)


def _iter_dirs(settings: Settings) -> list[Path]:
    """Configured music dirs plus auto-discovered web channels."""
    dirs = list(settings.music_dirs)
    root = settings.web_channels_root
    if root and root.is_dir():
        try:
            for child in sorted(root.iterdir(), key=lambda p: p.name):
                if child.is_dir():
                    dirs.append(child)
        except OSError:
            pass
    return dirs


async def _search_tracks(query: str, settings: Settings) -> tuple[list[dict], str | None]:
    """Try the query, then each fallback; return (tracks, query_that_worked)."""
    for candidate in (query, *settings.fallback_queries):
        url, title = await get_track_info(candidate)
        if not url or not title:
            continue
        mix_url = get_youtube_mix_playlist(url)
        tracks = await get_playlist(
            mix_url, limit=15, max_duration=settings.max_duration
        )
        if tracks:
            return tracks, candidate
    return [], None


async def process_dir(music_dir: Path, settings: Settings | None = None) -> None:
    """Process one channel folder if it holds a pending request."""
    settings = settings or get_settings()
    request_file = music_dir / settings.request_filename
    playlist_file = music_dir / settings.playlist_filename

    if not request_file.exists():
        return

    log.info("request found in %s", music_dir)
    try:
        existing_names = {
            f.name
            for f in music_dir.iterdir()
            if f.is_file()
            and f.name not in settings.excluded_files
            and f.suffix.lower() in _MEDIA_SUFFIXES
        }

        query = request_file.read_text(encoding="utf-8").strip()
        if not query:
            request_file.unlink(missing_ok=True)
            log.info("empty request removed [%s]", music_dir)
            return

        log.info("query=%r [%s]", query, music_dir)
        tracks, used_query = await _search_tracks(query, settings)

        if not tracks:
            # Prefix must stay recognisable as an error manifest by front-ends
            # that scan for "НЕ НАЙДЕНО"/"🚫" instead of a track list.
            playlist_file.write_text(
                f"🚫 НЕ НАЙДЕНО\n\n"
                f"По запросу «{query}» ничего не найдено, "
                f"и запасные варианты не сработали.\n\n"
                f"Попробуйте другой запрос.",
                encoding="utf-8",
            )
            request_file.unlink(missing_ok=True)
            log.warning("nothing found for %r [%s]", query, music_dir)
            return

        if len(tracks) >= settings.select_count:
            selected = [tracks[0]] + random.sample(
                tracks[1:], settings.select_count - 1
            )
        else:
            selected = tracks

        manifest = format_manifest([t["title"] for t in selected])
        playlist_file.write_text(manifest, encoding="utf-8")
        log.info(
            "wave written: %d tracks (query=%r) [%s]",
            len(selected),
            used_query,
            music_dir,
        )

        known = load_known_titles(music_dir, settings.known_filename)
        to_download = [t for t in selected if not is_known(t.get("title", ""), known)]
        if len(to_download) < len(selected):
            log.info("%d tracks already in library", len(selected) - len(to_download))
        if not to_download:
            request_file.unlink(missing_ok=True)
            log.info("all tracks present; request removed [%s]", music_dir)
            return

        music_dir.mkdir(parents=True, exist_ok=True)
        downloaded: set[str] = set()
        for i, track in enumerate(to_download, 1):
            log.info("[%d/%d] downloading: %s", i, len(to_download), track["title"])
            result = await download_and_convert(music_dir, track["url"], settings)
            if result:
                downloaded.add(Path(result).name)
                log.info("  ok: %s", Path(result).name)
            else:
                log.warning("  failed: %s", track["title"])
            await asyncio.sleep(random.uniform(2, 4))

        if existing_names:
            removed_names: list[str] = []
            for f in music_dir.iterdir():
                if (
                    f.is_file()
                    and f.name in existing_names
                    and f.name not in settings.excluded_files
                    and f.name not in downloaded
                ):
                    try:
                        f.unlink()
                        removed_names.append(f.name)
                    except OSError as exc:
                        log.warning("cannot remove %s: %s", f, exc)
            if removed_names:
                log.info("removed %d stale file(s): %s", len(removed_names), removed_names)

        if downloaded:
            request_file.unlink(missing_ok=True)
            log.info(
                "done: %d/%d downloaded; request removed [%s]",
                len(downloaded),
                len(to_download),
                music_dir,
            )
        else:
            log.warning("nothing downloaded; keeping request for retry [%s]", music_dir)

    except Exception:  # noqa: BLE001
        log.exception("process_dir(%s) failed", music_dir)
        with contextlib.suppress(OSError):
            request_file.unlink(missing_ok=True)


async def _amain() -> None:
    settings = get_settings()
    log.info(
        "worker started; watching: %s",
        ", ".join(str(d) for d in settings.music_dirs),
    )
    while True:
        pending: list[tuple[float, int, Path]] = []
        for idx, music_dir in enumerate(_iter_dirs(settings)):
            request_file = music_dir / settings.request_filename
            if request_file.exists():
                try:
                    mtime = request_file.stat().st_mtime
                except OSError:
                    mtime = 0.0
                pending.append((mtime, idx, music_dir))
        pending.sort()
        for _, _, music_dir in pending:
            await process_dir(music_dir, settings)
        await asyncio.sleep(10)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(_amain())


if __name__ == "__main__":
    main()
