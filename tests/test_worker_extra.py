from __future__ import annotations

from pathlib import Path

import pytest

from youtubot import worker


def _track(title: str, video_id: str) -> dict:
    return {"title": title, "url": f"https://youtu.be/{video_id}", "id": video_id}


class _Stop(Exception):
    """Sentinel used to stop the infinite ``_amain`` loop after one pass."""


class _RaisingRoot:
    def is_dir(self):
        return True

    def iterdir(self):
        raise OSError("cannot list")


# --------------------------------------------------------------------------- #
# _iter_dirs
# --------------------------------------------------------------------------- #


def test_iter_dirs_discovers_web_channels(make_settings, tmp_path):
    music = tmp_path / "m1"
    music.mkdir()
    root = tmp_path / "web"
    root.mkdir()
    (root / "chan2").mkdir()
    (root / "chan1").mkdir()
    (root / "not_a_dir.txt").write_text("x", encoding="utf-8")

    settings = make_settings(music_dirs=(music,), web_channels_root=root)

    assert worker._iter_dirs(settings) == [music, root / "chan1", root / "chan2"]


def test_iter_dirs_without_web_root(make_settings, tmp_path):
    music = tmp_path / "m1"
    music.mkdir()
    settings = make_settings(music_dirs=(music,), web_channels_root=None)
    assert worker._iter_dirs(settings) == [music]


def test_iter_dirs_swallows_oserror(make_settings, tmp_path):
    music = tmp_path / "m1"
    music.mkdir()
    settings = make_settings(music_dirs=(music,), web_channels_root=_RaisingRoot())
    assert worker._iter_dirs(settings) == [music]


# --------------------------------------------------------------------------- #
# _amain / main
# --------------------------------------------------------------------------- #


async def test_amain_builds_pending_once(make_settings, monkeypatch, tmp_path):
    music = tmp_path / "music"
    music.mkdir()
    (music / "request.txt").write_text("q", encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()  # no request -> exercises the "skip" branch
    settings = make_settings(music_dirs=(music, other), web_channels_root=None)

    monkeypatch.setattr(worker, "get_settings", lambda: settings)

    seen: list[Path] = []

    async def fake_process_dir(music_dir, _settings):
        seen.append(music_dir)

    monkeypatch.setattr(worker, "process_dir", fake_process_dir)

    async def stop_sleep(_delay):
        raise _Stop

    monkeypatch.setattr(worker.asyncio, "sleep", stop_sleep)

    with pytest.raises(_Stop):
        await worker._amain()

    assert seen == [music]


def test_main_runs_amain(monkeypatch):
    ran: list[bool] = []

    async def fake_amain():
        ran.append(True)

    monkeypatch.setattr(worker, "_amain", fake_amain)

    worker.main()

    assert ran == [True]


# --------------------------------------------------------------------------- #
# process_dir branches
# --------------------------------------------------------------------------- #


async def test_process_dir_samples_when_more_tracks_than_select(
    make_settings, monkeypatch, tmp_path
):
    music = tmp_path / "music"
    music.mkdir()
    (music / "request.txt").write_text("q", encoding="utf-8")
    settings = make_settings(music_dirs=(music,), web_channels_root=None, select_count=2)

    tracks = [_track(f"T{i}", f"v{i}") for i in range(4)]

    async def fake_search(query, _settings):
        return tracks, query

    monkeypatch.setattr(worker, "_search_tracks", fake_search)
    monkeypatch.setattr(worker.random, "sample", lambda seq, k: list(seq)[:k])
    monkeypatch.setattr(worker.random, "uniform", lambda a, b: 0.0)

    async def fake_download(dest, url, _settings):
        path = Path(dest) / f"{url.rsplit('/', 1)[-1]}.ogg"
        path.write_bytes(b"x")
        return str(path)

    monkeypatch.setattr(worker, "download_and_convert", fake_download)

    await worker.process_dir(music, settings)

    # Keep first track, sample (select_count - 1) more; manifest lists the real
    # downloaded file base names in download order.
    manifest = (music / "playlist.txt").read_text(encoding="utf-8")
    assert manifest == "v0\nv1\n"


async def test_process_dir_stale_removal_oserror_is_ignored(make_settings, monkeypatch, tmp_path):
    music = tmp_path / "music"
    music.mkdir()
    (music / "request.txt").write_text("q", encoding="utf-8")
    (music / "locked.ogg").write_bytes(b"x")
    settings = make_settings(music_dirs=(music,), web_channels_root=None)

    async def fake_search(query, _settings):
        return [_track("Fresh", "fffffffffff")], query

    monkeypatch.setattr(worker, "_search_tracks", fake_search)
    monkeypatch.setattr(worker.random, "uniform", lambda a, b: 0.0)

    async def fake_download(dest, url, _settings):
        path = Path(dest) / "fresh.ogg"
        path.write_bytes(b"new")
        return str(path)

    monkeypatch.setattr(worker, "download_and_convert", fake_download)

    real_unlink = Path.unlink

    def fake_unlink(self, *args, **kwargs):
        if self.name == "locked.ogg":
            raise OSError("locked")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fake_unlink)

    await worker.process_dir(music, settings)

    assert (music / "locked.ogg").exists()
    assert (music / "fresh.ogg").exists()


async def test_search_tracks_skips_empty_playlist_then_fallback(make_settings, monkeypatch):
    settings = make_settings(fallback_queries=("second",))

    async def fake_candidates(query):
        return [(f"url:{query}", f"title:{query}")]

    async def fake_playlist(url, limit=30, max_duration=420):
        if url.endswith("primary"):
            return []
        return [{"title": "T", "url": "u"}]

    monkeypatch.setattr(worker, "get_track_candidates", fake_candidates)
    monkeypatch.setattr(worker, "get_playlist", fake_playlist)
    monkeypatch.setattr(worker, "get_youtube_mix_playlist", lambda url: url)

    tracks, used = await worker._search_tracks("primary", settings)

    assert used == "second"
    assert tracks == [{"title": "T", "url": "u"}]


async def test_search_tracks_tries_next_candidate_on_empty_mix(make_settings, monkeypatch):
    settings = make_settings(fallback_queries=())

    async def fake_candidates(query):
        return [("url:first", "First"), ("url:second", "Second")]

    async def fake_playlist(url, limit=30, max_duration=420):
        if url == "url:first":
            return []
        return [{"title": "T", "url": "u"}]

    monkeypatch.setattr(worker, "get_track_candidates", fake_candidates)
    monkeypatch.setattr(worker, "get_playlist", fake_playlist)
    monkeypatch.setattr(worker, "get_youtube_mix_playlist", lambda url: url)

    tracks, used = await worker._search_tracks("primary", settings)

    # Same query, but the second candidate's Mix produced tracks.
    assert used == "primary"
    assert tracks == [{"title": "T", "url": "u"}]


async def test_search_tracks_skips_candidate_without_title(make_settings, monkeypatch):
    settings = make_settings(fallback_queries=())
    seen_urls: list[str] = []

    async def fake_candidates(query):
        return [("url:no-title", None), ("url:ok", "Ok")]

    async def fake_playlist(url, limit=30, max_duration=420):
        seen_urls.append(url)
        return [{"title": "T", "url": "u"}]

    monkeypatch.setattr(worker, "get_track_candidates", fake_candidates)
    monkeypatch.setattr(worker, "get_playlist", fake_playlist)
    monkeypatch.setattr(worker, "get_youtube_mix_playlist", lambda url: url)

    tracks, used = await worker._search_tracks("primary", settings)

    assert tracks == [{"title": "T", "url": "u"}]
    # The title-less candidate is skipped before building its mix.
    assert seen_urls == ["url:ok"]


async def test_process_dir_swallows_unexpected_error(make_settings, monkeypatch, tmp_path):
    music = tmp_path / "music"
    music.mkdir()
    (music / "request.txt").write_text("q", encoding="utf-8")
    settings = make_settings(music_dirs=(music,), web_channels_root=None)

    async def boom(_query, _settings):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(worker, "_search_tracks", boom)

    await worker.process_dir(music, settings)

    assert not (music / "request.txt").exists()
