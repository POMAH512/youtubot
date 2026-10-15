import os

from youtubot.config import get_settings


def _fresh_settings():
    get_settings.cache_clear()
    return get_settings()


def test_defaults(monkeypatch):
    for name in (
        "YOUTUBOT_DOWNLOADS_DIR",
        "YOUTUBOT_MUSIC_DIRS",
        "YOUTUBOT_FALLBACK_QUERIES",
        "YOUTUBOT_SELECT_COUNT",
        "YOUTUBOT_MAX_DURATION",
    ):
        monkeypatch.delenv(name, raising=False)
    settings = _fresh_settings()
    assert settings.downloads_dir.name == "downloads"
    assert settings.select_count == 6
    assert settings.max_duration == 420
    assert "зомб занят" in settings.fallback_queries
    assert settings.excluded_files == {"request.txt", "playlist.txt", "known.txt"}
    get_settings.cache_clear()


def test_env_overrides(monkeypatch):
    sep = os.pathsep
    monkeypatch.setenv("YOUTUBOT_SELECT_COUNT", "3")
    monkeypatch.setenv("YOUTUBOT_FALLBACK_QUERIES", f"first{sep}second")
    monkeypatch.setenv("YOUTUBOT_MAX_DURATION", "120")
    settings = _fresh_settings()
    assert settings.select_count == 3
    assert settings.fallback_queries == ("first", "second")
    assert settings.max_duration == 120
    get_settings.cache_clear()


def test_music_dirs_are_paths(monkeypatch):
    sep = os.pathsep
    monkeypatch.setenv("YOUTUBOT_MUSIC_DIRS", f"a{sep}b{sep}c")
    settings = _fresh_settings()
    assert [p.name for p in settings.music_dirs] == ["a", "b", "c"]
    get_settings.cache_clear()
