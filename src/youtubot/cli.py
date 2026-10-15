"""Одноразовый CLI: ищет на YouTube и скачивает N треков в Opus."""

from __future__ import annotations

import argparse
import asyncio
import logging
import random
from pathlib import Path

from .config import get_settings
from .download import download_and_convert
from .search import get_playlist, get_track_info, get_youtube_mix_playlist

log = logging.getLogger(__name__)


async def _run(query: str, count: int, out_dir: Path) -> int:
    settings = get_settings()
    url, title = await get_track_info(query)
    if not url:
        print(f"Ничего не найдено по запросу: {query}")
        return 1

    print(f"Найдено: {title}")
    mix_url = get_youtube_mix_playlist(url)
    tracks = await get_playlist(
        mix_url, limit=max(count * 3, 15), max_duration=settings.max_duration
    )
    if not tracks:
        print("Треки не найдены.")
        return 1

    if len(tracks) >= count:
        selected = [tracks[0]] + random.sample(tracks[1:], count - 1)
    else:
        selected = tracks

    out_dir.mkdir(parents=True, exist_ok=True)
    ok = 0
    for i, track in enumerate(selected, 1):
        print(f"[{i}/{len(selected)}] {track['title']}")
        result = await download_and_convert(out_dir, track["url"], settings)
        if result:
            ok += 1
            print(f"    -> {result}")
        else:
            print("    ! ошибка скачивания")
        await asyncio.sleep(random.uniform(2, 4))

    print(f"\nГотово: {ok}/{len(selected)} в {out_dir}")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(
        prog="youtubot",
        description="Поиск на YouTube и скачивание треков в Opus/ogg.",
    )
    parser.add_argument("query", help="Название трека или исполнитель")
    parser.add_argument(
        "-n",
        "--count",
        type=int,
        default=settings.select_count,
        help="Сколько треков скачать (по умолчанию %(default)s)",
    )
    parser.add_argument(
        "-o",
        "--out",
        type=Path,
        default=settings.downloads_dir / "cli",
        help="Каталог для сохранения (по умолчанию %(default)s)",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    return asyncio.run(_run(args.query, args.count, args.out))


if __name__ == "__main__":
    raise SystemExit(main())
