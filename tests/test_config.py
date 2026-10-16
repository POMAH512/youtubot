import os

from youtubot import config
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


def test_env_and_env_opt(monkeypatch):
    monkeypatch.delenv("YOUTUBOT_TEST_ENV", raising=False)
    assert config._env("YOUTUBOT_TEST_ENV", "fallback") == "fallback"
    assert config._env_opt("YOUTUBOT_TEST_ENV") is None

    monkeypatch.setenv("YOUTUBOT_TEST_ENV", "")
    assert config._env("YOUTUBOT_TEST_ENV", "fallback") == "fallback"
    assert config._env_opt("YOUTUBOT_TEST_ENV") is None

    monkeypatch.setenv("YOUTUBOT_TEST_ENV", "value")
    assert config._env("YOUTUBOT_TEST_ENV", "fallback") == "value"
    assert config._env_opt("YOUTUBOT_TEST_ENV") == "value"


def test_env_int_falls_back_on_bad_value(monkeypatch):
    monkeypatch.delenv("YOUTUBOT_TEST_INT", raising=False)
    assert config._env_int("YOUTUBOT_TEST_INT", 9) == 9

    monkeypatch.setenv("YOUTUBOT_TEST_INT", "not-a-number")
    assert config._env_int("YOUTUBOT_TEST_INT", 9) == 9

    monkeypatch.setenv("YOUTUBOT_TEST_INT", "5")
    assert config._env_int("YOUTUBOT_TEST_INT", 9) == 5


def test_env_list_splits_and_strips(monkeypatch):
    monkeypatch.delenv("YOUTUBOT_TEST_LIST", raising=False)
    assert config._env_list("YOUTUBOT_TEST_LIST", ("a", "b")) == ["a", "b"]

    sep = os.pathsep
    monkeypatch.setenv("YOUTUBOT_TEST_LIST", f" x {sep}{sep} y ")
    assert config._env_list("YOUTUBOT_TEST_LIST", ()) == ["x", "y"]


def test_load_dotenv_reads_and_filters(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "# comment\n\nA=1\nB=\"quoted\"\nC='single'\nNOEQUALS\nKEEP=from-file\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("KEEP", "already")
    for name in ("A", "B", "C"):
        monkeypatch.delenv(name, raising=False)

    try:
        config._load_dotenv()
        assert os.environ["A"] == "1"
        assert os.environ["B"] == "quoted"
        assert os.environ["C"] == "single"
        # An existing key is not overwritten.
        assert os.environ["KEEP"] == "already"
    finally:
        for name in ("A", "B", "C"):
            os.environ.pop(name, None)


def test_load_dotenv_swallows_read_error(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("A=1\n", encoding="utf-8")

    real_read_text = config.Path.read_text

    def boom(self, *args, **kwargs):
        if self.name == ".env":
            raise OSError("cannot read")
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(config.Path, "read_text", boom)

    config._load_dotenv()  # must not raise


def test_resolve_tool_prefers_explicit(monkeypatch):
    monkeypatch.setenv("YOUTUBOT_TEST_TOOL", "/opt/bin/tool")
    assert config._resolve_tool("YOUTUBOT_TEST_TOOL", "ffmpeg") == "/opt/bin/tool"


def test_resolve_tool_finds_bundled(monkeypatch, tmp_path):
    monkeypatch.delenv("YOUTUBOT_TEST_TOOL", raising=False)
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    bundled = tmp_path / "ffmpeg" / "ffmpeg"
    bundled.parent.mkdir(parents=True)
    bundled.write_text("bin", encoding="utf-8")
    assert config._resolve_tool("YOUTUBOT_TEST_TOOL", "ffmpeg") == str(bundled)


def test_resolve_tool_finds_bundled_exe(monkeypatch, tmp_path):
    monkeypatch.delenv("YOUTUBOT_TEST_TOOL", raising=False)
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(config.os, "name", "nt")
    exe = tmp_path / "ffmpeg" / "ffmpeg.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("bin", encoding="utf-8")
    assert config._resolve_tool("YOUTUBOT_TEST_TOOL", "ffmpeg") == str(exe)


def test_resolve_tool_returns_none_when_absent(monkeypatch, tmp_path):
    monkeypatch.delenv("YOUTUBOT_TEST_TOOL", raising=False)
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    assert config._resolve_tool("YOUTUBOT_TEST_TOOL", "ffmpeg") is None


def test_resolve_tool_posix_does_not_add_exe(monkeypatch, tmp_path):
    monkeypatch.delenv("YOUTUBOT_TEST_TOOL", raising=False)
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(config.os, "name", "posix")
    exe = tmp_path / "ffmpeg" / "ffmpeg.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("bin", encoding="utf-8")
    assert config._resolve_tool("YOUTUBOT_TEST_TOOL", "ffmpeg") is None
