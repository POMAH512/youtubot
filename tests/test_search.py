from __future__ import annotations

import types

from youtubot import search


class FakeYDL:
    """Fake ``yt_dlp.YoutubeDL`` context manager.

    ``responses`` is consumed one entry per ``extract_info`` call; an entry that
    is an ``Exception`` is raised to simulate a yt-dlp failure.
    """

    def __init__(self, opts, calls, responses):
        self.opts = opts
        self._calls = calls
        self._responses = responses
        calls.append(opts)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False):
        self._calls.append({"url": url, "download": download})
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _install(monkeypatch, responses):
    """Replace ``search.yt_dlp`` with a fake and return the recorded calls."""
    calls: list = []

    def factory(opts):
        return FakeYDL(opts, calls, responses)

    monkeypatch.setattr(search, "yt_dlp", types.SimpleNamespace(YoutubeDL=factory))
    return calls


def _entry(video_id: str, title: str | None = "Track", duration=None) -> dict:
    entry = {"id": video_id}
    if title is not None:
        entry["title"] = title
    if duration is not None:
        entry["duration"] = duration
    return entry


# --------------------------------------------------------------------------- #
# get_playlist
# --------------------------------------------------------------------------- #


async def test_get_playlist_dedups_and_builds_tracks(monkeypatch):
    responses = [
        {
            "entries": [
                _entry("aaaaaaaaaaa", "One", 100),
                _entry("aaaaaaaaaaa", "One duplicate", 100),
                _entry("bbbbbbbbbbb", "Two", 200),
            ]
        }
    ]
    _install(monkeypatch, responses)

    tracks = await search.get_playlist("mix", limit=10, max_duration=420)

    assert [t["id"] for t in tracks] == ["aaaaaaaaaaa", "bbbbbbbbbbb"]
    assert tracks[0]["title"] == "One"
    assert tracks[0]["url"] == "https://www.youtube.com/watch?v=aaaaaaaaaaa"
    assert tracks[0]["duration"] == "1:40"
    assert tracks[1]["duration"] == "3:20"


async def test_get_playlist_filters_long_tracks(monkeypatch):
    responses = [
        {
            "entries": [
                _entry("aaaaaaaaaaa", "Short", 100),
                _entry("bbbbbbbbbbb", "Long", 999),
                _entry("ccccccccccc", "NoDuration", None),
            ]
        }
    ]
    _install(monkeypatch, responses)

    tracks = await search.get_playlist("mix", limit=10, max_duration=420)

    assert [t["id"] for t in tracks] == ["aaaaaaaaaaa", "ccccccccccc"]
    assert tracks[1]["duration"] == "0:00"


async def test_get_playlist_uses_default_title(monkeypatch):
    responses = [{"entries": [_entry("aaaaaaaaaaa", None, 60)]}]
    _install(monkeypatch, responses)

    tracks = await search.get_playlist("mix", limit=10, max_duration=420)
    assert tracks[0]["title"] == "Без названия"


async def test_get_playlist_skips_falsy_and_idless_entries(monkeypatch):
    responses = [{"entries": [None, {"title": "no id"}, _entry("aaaaaaaaaaa", "Ok", 60)]}]
    _install(monkeypatch, responses)

    tracks = await search.get_playlist("mix", limit=10, max_duration=420)
    assert [t["id"] for t in tracks] == ["aaaaaaaaaaa"]


async def test_get_playlist_empty_entries(monkeypatch):
    _install(monkeypatch, [{"entries": []}])
    assert await search.get_playlist("mix", limit=10, max_duration=420) == []


async def test_get_playlist_error_returns_empty(monkeypatch):
    _install(monkeypatch, [RuntimeError("boom")])
    assert await search.get_playlist("mix", limit=10, max_duration=420) == []


async def test_get_playlist_paginates_until_limit(monkeypatch):
    first = {
        "entries": [_entry(f"v{i:010d}", f"T{i}", 60) for i in range(50)],
    }
    second = {
        "entries": [_entry(f"w{i:010d}", f"W{i}", 60) for i in range(5)],
    }
    calls = _install(monkeypatch, [first, second])

    tracks = await search.get_playlist("mix", limit=60, max_duration=420)

    assert len(tracks) == 55
    # calls == [opts1, extract1, opts2, extract2]
    assert calls[0]["playliststart"] == 1
    assert calls[0]["playlistend"] == 50
    assert calls[0]["extract_flat"] is True
    assert calls[0]["format"] == "bestaudio/best"
    assert calls[2]["playliststart"] == 51
    assert calls[2]["playlistend"] == 100
    assert calls[1] == {"url": "mix", "download": False}
    assert calls[3] == {"url": "mix", "download": False}


async def test_get_playlist_stops_at_limit(monkeypatch):
    responses = [{"entries": [_entry(f"v{i:010d}", f"T{i}", 60) for i in range(50)]}]
    _install(monkeypatch, responses)

    tracks = await search.get_playlist("mix", limit=3, max_duration=420)
    assert len(tracks) == 3


# --------------------------------------------------------------------------- #
# get_track_info
# --------------------------------------------------------------------------- #


async def test_get_track_info_picks_first_video(monkeypatch):
    responses = [
        {
            "entries": [
                {
                    "id": "UCaaaaaaaaaaaaaaaaaaaaaa",
                    "url": "https://www.youtube.com/channel/UC",
                    "title": "Artist",
                },
                {
                    "id": "dQw4w9WgXcQ",
                    "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                    "title": "Song",
                },
            ]
        }
    ]
    calls = _install(monkeypatch, responses)

    url, title = await search.get_track_info("query")

    assert url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert title == "Song"
    assert calls[0]["extract_flat"] is True
    assert calls[0]["noplaylist"] is True
    assert calls[1] == {"url": "ytsearch5:query", "download": False}


async def test_get_track_info_skips_channels(monkeypatch):
    responses = [
        {
            "entries": [
                {
                    "id": "UCaaaaaaaaaaaaaaaaaaaaaa",
                    "url": "https://www.youtube.com/channel/UC",
                    "title": "Artist",
                }
            ]
        }
    ]
    _install(monkeypatch, responses)

    assert await search.get_track_info("query") == (None, None)


async def test_get_track_info_error_returns_none(monkeypatch):
    _install(monkeypatch, [RuntimeError("boom")])
    assert await search.get_track_info("query") == (None, None)


async def test_get_track_info_empty_entries(monkeypatch):
    _install(monkeypatch, [{"entries": []}])
    assert await search.get_track_info("query") == (None, None)


# --------------------------------------------------------------------------- #
# get_track_candidates
# --------------------------------------------------------------------------- #


async def test_get_track_candidates_returns_videos_in_order(monkeypatch):
    responses = [
        {
            "entries": [
                {
                    "id": "UCaaaaaaaaaaaaaaaaaaaaaa",
                    "url": "https://www.youtube.com/channel/UC",
                    "title": "Artist",
                },
                _entry("dQw4w9WgXcQ", "Song A", 100),
                {"id": "UCA", "title": "Short id"},
                _entry("aaaaaaaaaaa", "Song B", 120),
                _entry("bbbbbbbbbbb", "Song C", 140),
            ]
        }
    ]
    calls = _install(monkeypatch, responses)

    candidates = await search.get_track_candidates("query", limit=2)

    assert candidates == [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "Song A"),
        ("https://www.youtube.com/watch?v=aaaaaaaaaaa", "Song B"),
    ]
    assert calls[0]["extract_flat"] is True
    assert calls[0]["noplaylist"] is True
    assert calls[1] == {"url": "ytsearch5:query", "download": False}


async def test_get_track_candidates_default_limit(monkeypatch):
    entries = [_entry(f"v{i:010d}", f"T{i}", 60) for i in range(5)]
    _install(monkeypatch, [{"entries": entries}])

    candidates = await search.get_track_candidates("query")
    assert len(candidates) == 3


async def test_get_track_candidates_error_returns_empty(monkeypatch):
    _install(monkeypatch, [RuntimeError("boom")])
    assert await search.get_track_candidates("query") == []


async def test_get_track_candidates_empty_entries(monkeypatch):
    _install(monkeypatch, [{"entries": []}])
    assert await search.get_track_candidates("query") == []
