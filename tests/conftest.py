"""Shared test fixtures.

``yt-dlp`` is a runtime dependency that is not necessarily installed in a dev
environment; the unit tests must never touch the network. When the real package
is missing we register a minimal stub so that ``youtubot.search`` (and the
modules importing it) stay importable. Tests that exercise the search layer
replace ``youtubot.search.yt_dlp`` with their own fakes.
"""

from __future__ import annotations

import importlib
import sys
import types

import pytest

from youtubot.config import Settings

if "yt_dlp" not in sys.modules:
    try:
        importlib.import_module("yt_dlp")
    except ModuleNotFoundError:
        _stub = types.ModuleType("yt_dlp")

        class _UnavailableYoutubeDL:  # pragma: no cover - always faked by tests
            def __init__(self, *args, **kwargs):
                raise RuntimeError("yt-dlp is not installed")

        _stub.YoutubeDL = _UnavailableYoutubeDL
        sys.modules["yt_dlp"] = _stub


@pytest.fixture
def make_settings(tmp_path):
    """Build a ``Settings`` instance rooted in the test ``tmp_path``."""

    def _make(**overrides):
        base = {
            "downloads_dir": tmp_path / "downloads",
            "music_dirs": (tmp_path / "music",),
            "web_channels_root": None,
            "cookies_file": tmp_path / "cookies.txt",
            "ffmpeg_location": None,
            "ffprobe_path": "ffprobe",
            "cache_dir": tmp_path / "cache",
            "botblock_flag": tmp_path / ".ytdlp_blocked",
            "botblock_cooldown": 1800,
            "select_count": 6,
            "max_duration": 420,
            "fallback_queries": ("зомб занят",),
        }
        base.update(overrides)
        return Settings(**base)

    return _make
