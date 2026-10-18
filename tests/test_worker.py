from __future__ import annotations

from pathlib import Path

from youtubot import worker


def _track(title: str, video_id: str) -> dict:
    return {"title": title, "url": f"https://youtu.be/{video_id}", "id": video_id}


def _make_music(tmp_path: Path) -> Path:
    music = tmp_path / "music"
    music.mkdir()
    return music


def _settings(make_settings, music: Path):
    return make_settings(music_dirs=(music,), web_channels_root=None)


async def test_missing_request_is_noop(make_settings, monkeypatch, tmp_path):
    music = _make_music(tmp_path)
    settings = _settings(make_settings, music)

    async def boom(*args, **kwargs):  # pragma: no cover - must not run
        raise AssertionError("search must not run without a request")

    monkeypatch.setattr(worker, "_search_tracks", boom)

    await worker.process_dir(music, settings)
    assert list(music.iterdir()) == []


async def test_empty_request_is_discarded_without_search(make_settings, monkeypatch, tmp_path):
    music = _make_music(tmp_path)
    (music / "request.txt").write_text("   \n", encoding="utf-8")
    settings = _settings(make_settings, music)

    searched: list[str] = []

    async def fake_search(query, _settings):
        searched.append(query)
        return [], None

    monkeypatch.setattr(worker, "_search_tracks", fake_search)

    await worker.process_dir(music, settings)

    assert not (music / "request.txt").exists()
    assert not (music / "playlist.txt").exists()
    assert searched == []


async def test_not_found_manifest_written(make_settings, monkeypatch, tmp_path):
    music = _make_music(tmp_path)
    (music / "request.txt").write_text("романтика", encoding="utf-8")
    settings = _settings(make_settings, music)

    async def fake_search(query, _settings):
        return [], None

    monkeypatch.setattr(worker, "_search_tracks", fake_search)

    await worker.process_dir(music, settings)

    text = (music / "playlist.txt").read_text(encoding="utf-8")
    assert text.startswith("🚫 НЕ НАЙДЕНО")
    assert "романтика" in text
    assert not (music / "request.txt").exists()


async def test_known_tracks_are_not_downloaded(make_settings, monkeypatch, tmp_path):
    music = _make_music(tmp_path)
    (music / "request.txt").write_text("query", encoding="utf-8")
    (music / "known.txt").write_text("Known Song\n", encoding="utf-8")
    settings = _settings(make_settings, music)

    tracks = [_track("Known Song", "aaaaaaaaaaa"), _track("Brand New Track", "bbbbbbbbbbb")]

    async def fake_search(query, _settings):
        return tracks, query

    monkeypatch.setattr(worker, "_search_tracks", fake_search)
    monkeypatch.setattr(worker.random, "uniform", lambda a, b: 0.0)

    downloaded: list[str] = []

    async def fake_download(dest, url, _settings):
        path = Path(dest) / f"{url.rsplit('/', 1)[-1]}.ogg"
        path.write_bytes(b"x")
        downloaded.append(url)
        return str(path)

    monkeypatch.setattr(worker, "download_and_convert", fake_download)

    await worker.process_dir(music, settings)

    assert downloaded == ["https://youtu.be/bbbbbbbbbbb"]
    # The manifest lists the REAL downloaded file base name, not the raw titles.
    manifest = (music / "playlist.txt").read_text(encoding="utf-8")
    assert manifest == "bbbbbbbbbbb\n"
    assert (music / "bbbbbbbbbbb.ogg").exists()
    assert "Known Song" not in manifest


async def test_manifest_lists_real_downloaded_file_names(make_settings, monkeypatch, tmp_path):
    music = _make_music(tmp_path)
    (music / "request.txt").write_text("query", encoding="utf-8")
    settings = _settings(make_settings, music)

    # Raw YouTube title differs from the sanitised file name yt-dlp produces.
    tracks = [_track("Raw Title (Official Video)", "vid1"), _track("Another", "vid2")]

    async def fake_search(query, _settings):
        return tracks, query

    monkeypatch.setattr(worker, "_search_tracks", fake_search)
    monkeypatch.setattr(worker.random, "uniform", lambda a, b: 0.0)

    async def fake_download(dest, url, _settings):
        name = "Clean_Name_1" if url.endswith("vid1") else "clean name 2"
        path = Path(dest) / f"{name}.ogg"
        path.write_bytes(b"x")
        return str(path)

    monkeypatch.setattr(worker, "download_and_convert", fake_download)

    await worker.process_dir(music, settings)

    manifest = (music / "playlist.txt").read_text(encoding="utf-8")
    assert manifest == "Clean_Name_1\nclean name 2\n"
    # Every manifest line must correspond to a file actually on disk.
    for line in manifest.splitlines():
        assert (music / f"{line}.ogg").exists()
    assert not (music / "Raw Title (Official Video).ogg").exists()


async def test_all_tracks_known_removes_request(make_settings, monkeypatch, tmp_path):
    music = _make_music(tmp_path)
    (music / "request.txt").write_text("query", encoding="utf-8")
    (music / "known.txt").write_text("Fresh\n", encoding="utf-8")
    settings = _settings(make_settings, music)

    async def fake_search(query, _settings):
        return [_track("Fresh", "ccccccccccc")], query

    monkeypatch.setattr(worker, "_search_tracks", fake_search)

    async def boom(*args, **kwargs):  # pragma: no cover - must not run
        raise AssertionError("nothing should be downloaded")

    monkeypatch.setattr(worker, "download_and_convert", boom)

    await worker.process_dir(music, settings)

    assert not (music / "request.txt").exists()


async def test_stale_files_removed_after_wave(make_settings, monkeypatch, tmp_path):
    music = _make_music(tmp_path)
    (music / "request.txt").write_text("query", encoding="utf-8")
    (music / "old.ogg").write_bytes(b"old")
    (music / "old.jpg").write_bytes(b"old")
    settings = _settings(make_settings, music)

    async def fake_search(query, _settings):
        return [_track("Fresh", "ddddddddddd")], query

    monkeypatch.setattr(worker, "_search_tracks", fake_search)
    monkeypatch.setattr(worker.random, "uniform", lambda a, b: 0.0)

    async def fake_download(dest, url, _settings):
        path = Path(dest) / "fresh.ogg"
        path.write_bytes(b"new")
        return str(path)

    monkeypatch.setattr(worker, "download_and_convert", fake_download)

    await worker.process_dir(music, settings)

    assert not (music / "old.ogg").exists()
    assert not (music / "old.jpg").exists()
    assert (music / "fresh.ogg").exists()
    assert not (music / "request.txt").exists()


async def test_failed_downloads_keep_request(make_settings, monkeypatch, tmp_path):
    music = _make_music(tmp_path)
    (music / "request.txt").write_text("query", encoding="utf-8")
    settings = _settings(make_settings, music)

    async def fake_search(query, _settings):
        return [_track("Fresh", "eeeeeeeeeee")], query

    monkeypatch.setattr(worker, "_search_tracks", fake_search)
    monkeypatch.setattr(worker.random, "uniform", lambda a, b: 0.0)

    async def fake_download(dest, url, _settings):
        return None

    monkeypatch.setattr(worker, "download_and_convert", fake_download)

    await worker.process_dir(music, settings)

    assert (music / "request.txt").exists()


async def test_search_tracks_uses_fallback(make_settings, monkeypatch):
    settings = make_settings(fallback_queries=("fallback",))
    calls: list[tuple] = []

    async def fake_candidates(query):
        calls.append(("candidates", query))
        if query == "fallback":
            return [("https://youtu.be/vid", "T")]
        return []

    async def fake_playlist(url, limit=30, max_duration=420):
        calls.append(("playlist", url, limit, max_duration))
        return [{"title": "T", "url": "u"}]

    monkeypatch.setattr(worker, "get_track_candidates", fake_candidates)
    monkeypatch.setattr(worker, "get_playlist", fake_playlist)
    monkeypatch.setattr(worker, "get_youtube_mix_playlist", lambda url: f"mix:{url}")

    tracks, used = await worker._search_tracks("primary", settings)

    assert used == "fallback"
    assert tracks == [{"title": "T", "url": "u"}]
    assert calls[0] == ("candidates", "primary")
    assert ("playlist", "mix:https://youtu.be/vid", 15, settings.max_duration) in calls


async def test_search_tracks_returns_empty_when_nothing_works(make_settings, monkeypatch):
    settings = make_settings(fallback_queries=())

    async def fake_candidates(query):
        return []

    monkeypatch.setattr(worker, "get_track_candidates", fake_candidates)

    tracks, used = await worker._search_tracks("primary", settings)
    assert tracks == []
    assert used is None
