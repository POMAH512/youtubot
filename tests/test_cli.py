from __future__ import annotations

import runpy
from pathlib import Path

import pytest

from youtubot import cli
from youtubot.config import get_settings


async def _spy_run(query, count, out):
    _spy_run.captured = {"query": query, "count": count, "out": out}
    return 0


# --------------------------------------------------------------------------- #
# argparse / main
# --------------------------------------------------------------------------- #


def test_main_parses_query_count_and_out(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "_run", _spy_run)
    out = tmp_path / "out"

    assert cli.main(["song", "-n", "3", "-o", str(out)]) == 0

    assert _spy_run.captured == {"query": "song", "count": 3, "out": out}
    assert isinstance(_spy_run.captured["out"], Path)


def test_main_defaults_come_from_settings(monkeypatch):
    monkeypatch.setattr(cli, "_run", _spy_run)
    get_settings.cache_clear()
    settings = get_settings()

    assert cli.main(["song"]) == 0

    captured = _spy_run.captured
    assert captured["query"] == "song"
    assert captured["count"] == settings.select_count
    assert captured["out"] == settings.downloads_dir / "cli"


def test_main_verbose_flag(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "_run", _spy_run)
    assert cli.main(["song", "-v", "-o", str(tmp_path)]) == 0


def test_main_rejects_non_int_count():
    with pytest.raises(SystemExit):
        cli.main(["song", "-n", "not-a-number"])


def test_main_requires_query():
    with pytest.raises(SystemExit):
        cli.main([])


# --------------------------------------------------------------------------- #
# _run
# --------------------------------------------------------------------------- #


async def test_run_returns_1_when_no_track_info(monkeypatch, tmp_path, capsys):
    async def fake_info(query):
        return None, None

    monkeypatch.setattr(cli, "get_track_info", fake_info)

    downloaded: list = []

    async def fake_download(*args, **kwargs):  # pragma: no cover - must not run
        downloaded.append(1)
        return "x"

    monkeypatch.setattr(cli, "download_and_convert", fake_download)

    rc = await cli._run("q", 3, tmp_path / "out")

    assert rc == 1
    assert downloaded == []
    assert "Ничего не найдено" in capsys.readouterr().out


async def test_run_returns_1_when_no_tracks(monkeypatch, tmp_path, capsys):
    async def fake_info(query):
        return "https://youtu.be/x", "Title"

    async def fake_playlist(url, limit=30, max_duration=420):
        return []

    monkeypatch.setattr(cli, "get_track_info", fake_info)
    monkeypatch.setattr(cli, "get_youtube_mix_playlist", lambda url: "mix")
    monkeypatch.setattr(cli, "get_playlist", fake_playlist)

    rc = await cli._run("q", 3, tmp_path / "out")

    assert rc == 1
    assert "Треки не найдены" in capsys.readouterr().out


async def test_run_downloads_selected_tracks(monkeypatch, tmp_path, capsys):
    tracks = [{"title": f"T{i}", "url": f"u{i}"} for i in range(5)]
    calls: dict = {}

    async def fake_info(query):
        return "https://youtu.be/x", "Title"

    async def fake_playlist(url, limit=30, max_duration=420):
        calls["limit"] = limit
        calls["max_duration"] = max_duration
        return tracks

    monkeypatch.setattr(cli, "get_track_info", fake_info)
    monkeypatch.setattr(cli, "get_youtube_mix_playlist", lambda url: "mix")
    monkeypatch.setattr(cli, "get_playlist", fake_playlist)
    monkeypatch.setattr(cli.random, "sample", lambda seq, k: list(seq)[:k])
    monkeypatch.setattr(cli.random, "uniform", lambda a, b: 0.0)

    seen: list[str] = []

    async def fake_download(dest, url, settings):
        seen.append(url)
        return str(Path(dest) / f"{url}.ogg")

    monkeypatch.setattr(cli, "download_and_convert", fake_download)

    out = tmp_path / "out"
    rc = await cli._run("q", 3, out)

    assert rc == 0
    # first track always kept, then random sample of the rest (deterministic here)
    assert seen == ["u0", "u1", "u2"]
    assert out.is_dir()
    assert "Готово: 3/3" in capsys.readouterr().out
    assert calls["limit"] == 15


async def test_run_returns_1_when_all_downloads_fail(monkeypatch, tmp_path, capsys):
    tracks = [{"title": f"T{i}", "url": f"u{i}"} for i in range(5)]

    async def fake_info(query):
        return "https://youtu.be/x", "Title"

    async def fake_playlist(url, limit=30, max_duration=420):
        return tracks

    monkeypatch.setattr(cli, "get_track_info", fake_info)
    monkeypatch.setattr(cli, "get_youtube_mix_playlist", lambda url: "mix")
    monkeypatch.setattr(cli, "get_playlist", fake_playlist)
    monkeypatch.setattr(cli.random, "sample", lambda seq, k: list(seq)[:k])
    monkeypatch.setattr(cli.random, "uniform", lambda a, b: 0.0)

    async def fake_download(dest, url, settings):
        return None

    monkeypatch.setattr(cli, "download_and_convert", fake_download)

    rc = await cli._run("q", 3, tmp_path / "out")

    assert rc == 1
    assert "Готово: 0/3" in capsys.readouterr().out


async def test_run_uses_all_tracks_when_fewer_than_count(monkeypatch, tmp_path, capsys):
    tracks = [{"title": "A", "url": "u0"}, {"title": "B", "url": "u1"}]

    async def fake_info(query):
        return "https://youtu.be/x", "Title"

    async def fake_playlist(url, limit=30, max_duration=420):
        return tracks

    monkeypatch.setattr(cli, "get_track_info", fake_info)
    monkeypatch.setattr(cli, "get_youtube_mix_playlist", lambda url: "mix")
    monkeypatch.setattr(cli, "get_playlist", fake_playlist)
    monkeypatch.setattr(cli.random, "uniform", lambda a, b: 0.0)

    seen: list[str] = []

    async def fake_download(dest, url, settings):
        seen.append(url)
        return str(Path(dest) / f"{url}.ogg")

    monkeypatch.setattr(cli, "download_and_convert", fake_download)

    rc = await cli._run("q", 5, tmp_path / "out")

    assert rc == 0
    assert seen == ["u0", "u1"]
    assert "Готово: 2/2" in capsys.readouterr().out


def test_main_module_raises_system_exit(monkeypatch):
    monkeypatch.setattr(cli, "main", lambda: 0)

    with pytest.raises(SystemExit) as excinfo:
        runpy.run_module("youtubot.__main__", run_name="__main__")

    assert excinfo.value.code == 0
