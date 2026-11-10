"""Файловый воркер.

Следит за папками каналов в ожидании файла ``request.txt``, собирает волну
треков из YouTube Mix, пишет манифест волны в ``playlist.txt`` и скачивает
треки, которых ещё нет в локальной библиотеке (``known.txt``).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
from pathlib import Path

from .config import Settings, get_settings
from .download import download_and_convert
from .library import (
    format_manifest_entries,
    format_manifest_from_files,
    is_known,
    is_known_id,
    known_norm,
    load_known,
)
from .search import get_playlist, get_track_candidates, get_youtube_mix_playlist

log = logging.getLogger(__name__)

_MEDIA_SUFFIXES = frozenset({".ogg", ".opus", ".webm", ".m4a", ".mp3", ".jpg", ".webp", ".png"})


def _iter_dirs(settings: Settings) -> list[Path]:
    """Настроенные музыкальные каталоги плюс автообнаруженные веб-каналы."""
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
    """Пробует запрос, затем каждый запасной; возвращает (треки, сработавший_запрос).

    Для каждого запроса перебирает кандидатов из ``ytsearch5`` (первый может
    оказаться немузыкальным видео с пустым миксом), переходя к следующему, пока
    микс не даст треки.
    """
    for candidate in (query, *settings.fallback_queries):
        for track_url, track_title in await get_track_candidates(candidate):
            if not track_url or not track_title:
                continue
            mix_url = get_youtube_mix_playlist(track_url)
            tracks = await get_playlist(mix_url, limit=15, max_duration=settings.max_duration)
            if tracks:
                return tracks, candidate
    return [], None


async def process_dir(music_dir: Path, settings: Settings | None = None) -> None:
    """Обрабатывает одну папку канала, если в ней есть ожидающий запрос."""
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
            # Префикс должен оставаться распознаваемым как манифест ошибки для
            # фронтендов, которые ищут "НЕ НАЙДЕНО"/"🚫" вместо списка треков.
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
            selected = [tracks[0]] + random.sample(tracks[1:], settings.select_count - 1)
        else:
            selected = tracks

        known_ids, known, known_v2 = load_known(music_dir, settings.known_filename)
        to_download = [
            t
            for t in selected
            if not is_known_id(t.get("id"), known_ids)
            and not is_known(t.get("title", ""), known)
        ]
        if len(to_download) < len(selected):
            log.info("%d tracks already in library", len(selected) - len(to_download))
        if not to_download and not known_v2:
            # Старый клиент (без #v2) умеет играть только скачанное — нечего
            # выкладывать. Новому (v2) пишем плейлист целиком и ниже.
            request_file.unlink(missing_ok=True)
            log.info("all tracks present; request removed [%s]", music_dir)
            return

        music_dir.mkdir(parents=True, exist_ok=True)
        # (имя файла, video_id, длительность) — для манифеста v2.
        downloaded: list[tuple[str, str, str]] = []
        # video_id → имя файла: чтобы в манифесте новые пункты шли со своим
        # реальным именем, а не с сырым названием YouTube.
        downloaded_by_id: dict[str, str] = {}
        for i, track in enumerate(to_download, 1):
            log.info("[%d/%d] downloading: %s", i, len(to_download), track["title"])
            result = await download_and_convert(music_dir, track["url"], settings)
            if result:
                name = Path(result).name
                video_id = str(track.get("id") or "")
                downloaded.append(
                    (name, video_id, str(track.get("duration") or ""))
                )
                if video_id:
                    downloaded_by_id[video_id] = name
                log.info("  ok: %s", name)
            else:
                log.warning("  failed: %s", track["title"])
            await asyncio.sleep(random.uniform(2, 4))

        downloaded_names = {name for name, _id, _dur in downloaded}

        if existing_names:
            removed_names: list[str] = []
            for f in music_dir.iterdir():
                if (
                    f.is_file()
                    and f.name in existing_names
                    and f.name not in settings.excluded_files
                    and f.name not in downloaded_names
                ):
                    try:
                        f.unlink()
                        removed_names.append(f.name)
                    except OSError as exc:
                        log.warning("cannot remove %s: %s", f, exc)
            if removed_names:
                log.info("removed %d stale file(s): %s", len(removed_names), removed_names)

        # Манифест пишем ПОСЛЕ загрузки. v2 — ВСЯ выборка (плейлист до 6) в
        # порядке выдачи: новые пункты с реальным именем файла (yt-dlp санитайзит
        # название), уже имеющиеся — с YouTube-названием и ПОДСКАЗКОЙ (4-е поле:
        # норма локального файла из known.txt) — клиент сыграет их с диска.
        # Legacy-клиенту (без #v2) по-прежнему только скачанные имена.
        manifest_entries: list[tuple] = []
        if known_v2:
            for track in selected:
                video_id = str(track.get("id") or "").strip()
                duration = str(track.get("duration") or "").strip()
                title = str(track.get("title") or "").strip()
                name = downloaded_by_id.get(video_id)
                if name and (music_dir / name).is_file():
                    manifest_entries.append((Path(name).stem, video_id, duration))
                    continue
                hint = known_norm(title, video_id, known_ids, known)
                if hint:
                    manifest_entries.append((title, video_id, duration, hint))
        else:
            manifest_entries = [
                (Path(name).stem, video_id, duration)
                for name, video_id, duration in downloaded
                if (music_dir / name).is_file()
            ]
        if manifest_entries:
            text = (
                format_manifest_entries(manifest_entries)
                if known_v2
                else format_manifest_from_files(
                    [str(entry[0]) for entry in manifest_entries]
                )
            )
            playlist_file.write_text(text, encoding="utf-8")
            log.info(
                "manifest written: %d item(s) (query=%r, v2=%s) [%s]",
                len(manifest_entries),
                used_query,
                known_v2,
                music_dir,
            )

        if downloaded:
            request_file.unlink(missing_ok=True)
            log.info(
                "done: %d/%d downloaded; request removed [%s]",
                len(downloaded),
                len(to_download),
                music_dir,
            )
        elif to_download:
            log.warning("nothing downloaded; keeping request for retry [%s]", music_dir)
        else:
            # Всё уже было в библиотеке: плейлист выложен из известных пунктов.
            request_file.unlink(missing_ok=True)
            log.info("all tracks present; playlist written [%s]", music_dir)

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
