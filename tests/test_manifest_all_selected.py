"""Манифест v2 = ВСЯ выборка плейлиста (до 6), а не только новые треки.

Сервер скачивает лишь отсутствующее, но в ``playlist.txt`` кладёт все пункты
в порядке выдачи. Для уже имеющихся клиент получает 4-е поле — норму
локального файла (из ``known.txt``), по ней играет пункт с диска.
"""

from __future__ import annotations

from pathlib import Path

from youtubot import worker
from youtubot.library import format_manifest_entries, known_norm, load_known


def _track(title: str, video_id: str, duration: str = "") -> dict:
    return {
        "title": title,
        "url": f"https://youtu.be/{video_id}",
        "id": video_id,
        "duration": duration,
    }


def _make_music(tmp_path: Path) -> Path:
    music = tmp_path / "music"
    music.mkdir()
    return music


def _settings(make_settings, music: Path):
    return make_settings(music_dirs=(music,), web_channels_root=None)


def test_load_known_keeps_id_to_client_norm_map(tmp_path) -> None:
    music = _make_music(tmp_path)
    (music / "known.txt").write_text(
        "#v2\nvid1|Кино - Группа крови\nбез id\n", encoding="utf-8"
    )

    ids, norms, v2 = load_known(music)

    assert v2 is True
    assert ids == {"vid1": "кино группа крови"}
    assert norms == {"кино группа крови", "без id"}


def test_known_norm_prefers_video_id(tmp_path) -> None:
    ids = {"vid1": "григорий лепс водопадом"}
    norms = {"григорий лепс водопадом"}

    # YouTube-название английское, но id известен → норма локального файла.
    assert (
        known_norm("Grigory Leps - Waterfall", "vid1", ids, norms)
        == "григорий лепс водопадом"
    )
    # Без id — по нормализованному названию.
    assert known_norm("Кино - Группа крови", "", {}, {"кино группа крови"}) == (
        "кино группа крови"
    )
    assert known_norm("Something Else", "", {}, {"кино группа крови"}) == ""


def test_format_manifest_entries_with_hint() -> None:
    text = format_manifest_entries(
        [
            ("New File", "vid2", "3:45"),
            ("Grigory Leps - Waterfall", "vid1", "4:00", "григорий лепс водопадом"),
        ]
    )

    assert text.splitlines() == [
        "New File\tvid2\t3:45",
        "Grigory Leps - Waterfall\tvid1\t4:00\tгригорий лепс водопадом",
    ]


async def test_all_known_v2_still_writes_full_playlist(
    make_settings, monkeypatch, tmp_path
) -> None:
    """Все 6 уже в библиотеке → плейлист всё равно выкладывается (играем с диска)."""
    music = _make_music(tmp_path)
    (music / "request.txt").write_text("query", encoding="utf-8")
    (music / "known.txt").write_text(
        "#v2\nvid1|кино группа крови\n", encoding="utf-8"
    )
    settings = _settings(make_settings, music)
    tracks = [_track("Kino - Gruppa Krovi", "vid1", "4:44")]

    async def fake_search(query, _settings):
        return tracks, query

    async def boom(*args, **kwargs):  # pragma: no cover - качать нечего
        raise AssertionError("nothing should be downloaded")

    monkeypatch.setattr(worker, "_search_tracks", fake_search)
    monkeypatch.setattr(worker, "download_and_convert", boom)

    await worker.process_dir(music, settings)

    manifest = (music / "playlist.txt").read_text(encoding="utf-8")
    assert manifest == "Kino - Gruppa Krovi\tvid1\t4:44\tкино группа крови\n"
    assert not (music / "request.txt").exists()


async def test_mixed_playlist_keeps_order_and_hints(
    make_settings, monkeypatch, tmp_path
) -> None:
    """Порядок выдачи сохраняется: новый пункт и знакомый идут как выбраны."""
    music = _make_music(tmp_path)
    (music / "request.txt").write_text("query", encoding="utf-8")
    (music / "known.txt").write_text("#v2\nvid1|кино группа крови\n", encoding="utf-8")
    settings = _settings(make_settings, music)
    tracks = [
        _track("Fresh Track", "vid2", "3:00"),
        _track("Kino - Gruppa Krovi", "vid1", "4:44"),
    ]

    async def fake_search(query, _settings):
        return tracks, query

    async def fake_download(dest, url, _settings):
        path = Path(dest) / "fresh track.ogg"
        path.write_bytes(b"x")
        return str(path)

    monkeypatch.setattr(worker, "_search_tracks", fake_search)
    monkeypatch.setattr(worker, "download_and_convert", fake_download)
    monkeypatch.setattr(worker.random, "uniform", lambda a, b: 0.0)

    await worker.process_dir(music, settings)

    manifest = (music / "playlist.txt").read_text(encoding="utf-8")
    assert manifest.splitlines() == [
        "fresh track\tvid2\t3:00",
        "Kino - Gruppa Krovi\tvid1\t4:44\tкино группа крови",
    ]
