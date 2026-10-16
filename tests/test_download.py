from __future__ import annotations

import os
import time

import pytest

from youtubot import download


class FakeProcess:
    """Minimal stand-in for ``asyncio.subprocess.Process``."""

    def __init__(self, returncode=0, stdout=b"", stderr=b""):
        self.returncode = returncode
        self._stdout = stdout
        self._stderr = stderr

    async def communicate(self):
        return self._stdout, self._stderr


# --------------------------------------------------------------------------- #
# bot-check flag lifecycle
# --------------------------------------------------------------------------- #


def test_cooldown_inactive_without_flag(make_settings):
    assert download.cooldown_active(make_settings()) is False


def test_mark_and_clear_bot_block(make_settings):
    settings = make_settings()
    download.mark_bot_block(settings)
    assert settings.botblock_flag.exists()
    assert download.cooldown_active(settings) is True

    download.clear_bot_block(settings)
    assert not settings.botblock_flag.exists()
    assert download.cooldown_active(settings) is False


def test_mark_bot_block_swallows_oserror(make_settings, tmp_path):
    settings = make_settings(botblock_flag=tmp_path / "missing" / ".ytdlp_blocked")
    download.mark_bot_block(settings)  # must not raise
    assert download.cooldown_active(settings) is False


def test_clear_bot_block_missing_file_is_noop(make_settings):
    download.clear_bot_block(make_settings())  # must not raise


def test_cooldown_expires_after_timeout(make_settings, monkeypatch):
    settings = make_settings(botblock_cooldown=100)
    download.mark_bot_block(settings)
    now = time.time()

    monkeypatch.setattr(download.time, "time", lambda: now + 50)
    assert download.cooldown_active(settings) is True

    monkeypatch.setattr(download.time, "time", lambda: now + 101)
    assert download.cooldown_active(settings) is False


# --------------------------------------------------------------------------- #
# marker detection
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "text",
    [
        "Sign in to confirm you're not a bot",
        "LOGIN_REQUIRED",
        "Please confirm you're not a bot",
    ],
)
def test_bot_blocked_detects_markers(text):
    assert download._bot_blocked(text) is True


def test_bot_blocked_false_for_other_output():
    assert download._bot_blocked("HTTP Error 403: Forbidden") is False
    assert download._bot_blocked("") is False


# --------------------------------------------------------------------------- #
# _extract_audio_path
# --------------------------------------------------------------------------- #


def test_extract_audio_path_prefers_printed_audio_path(tmp_path):
    dest = tmp_path / "d"
    dest.mkdir()
    audio = dest / "song.opus"
    audio.write_bytes(b"x")

    stdout = f"some log line\n{audio}\n".encode()
    assert download._extract_audio_path(stdout, dest) == str(audio)


def test_extract_audio_path_returns_existing_last_line(tmp_path):
    dest = tmp_path / "d"
    dest.mkdir()
    other = dest / "notes.txt"
    other.write_bytes(b"x")

    stdout = f"loading\n{other}\n".encode()
    assert download._extract_audio_path(stdout, dest) == str(other)


def test_extract_audio_path_falls_back_to_freshest_audio(tmp_path):
    dest = tmp_path / "d"
    dest.mkdir()
    old = dest / "old.ogg"
    old.write_bytes(b"x")
    new = dest / "new.ogg"
    new.write_bytes(b"x")

    base = time.time()
    os.utime(old, (base - 100, base - 100))
    os.utime(new, (base, base))

    assert download._extract_audio_path(b"", dest, since=base) == str(new)


def test_extract_audio_path_respects_since_cutoff(tmp_path):
    dest = tmp_path / "d"
    dest.mkdir()
    (dest / "old.ogg").write_bytes(b"x")

    future = time.time() + 1000
    assert download._extract_audio_path(b"", dest, since=future) is None


def test_extract_audio_path_none_when_no_files(tmp_path):
    dest = tmp_path / "d"
    dest.mkdir()
    assert download._extract_audio_path(b"", dest) is None


def test_extract_audio_path_printed_path_missing_uses_fallback(tmp_path):
    dest = tmp_path / "d"
    dest.mkdir()
    fresh = dest / "fresh.ogg"
    fresh.write_bytes(b"x")

    stdout = b"/nonexistent/gone.opus\n"
    assert download._extract_audio_path(stdout, dest) == str(fresh)


# --------------------------------------------------------------------------- #
# _ensure_ogg
# --------------------------------------------------------------------------- #


def test_ensure_ogg_keeps_existing_ogg(tmp_path):
    f = tmp_path / "a.ogg"
    f.write_bytes(b"x")
    assert download._ensure_ogg(str(f)) == str(f)


def test_ensure_ogg_renames_non_ogg(tmp_path):
    f = tmp_path / "a.opus"
    f.write_bytes(b"x")

    result = download._ensure_ogg(str(f))
    assert result == str(tmp_path / "a.ogg")
    assert (tmp_path / "a.ogg").exists()
    assert not f.exists()


def test_ensure_ogg_returns_original_on_replace_failure(tmp_path, monkeypatch):
    f = tmp_path / "a.webm"
    f.write_bytes(b"x")

    def boom(src, dst):
        raise OSError("denied")

    monkeypatch.setattr(download.os, "replace", boom)
    assert download._ensure_ogg(str(f)) == str(f)


# --------------------------------------------------------------------------- #
# --ffmpeg-location
# --------------------------------------------------------------------------- #


def test_ffmpeg_args_empty_when_unset(make_settings):
    assert download._ffmpeg_args(make_settings(ffmpeg_location=None)) == []


def test_ffmpeg_args_passes_explicit_location(make_settings):
    settings = make_settings(ffmpeg_location=r"C:\ff\ffmpeg.exe")
    assert download._ffmpeg_args(settings) == [
        "--ffmpeg-location",
        r"C:\ff\ffmpeg.exe",
    ]


# --------------------------------------------------------------------------- #
# download_and_convert (subprocess fully mocked)
# --------------------------------------------------------------------------- #


def _patch_exec(monkeypatch, handler):
    calls = []

    async def fake_exec(*args, **kwargs):
        calls.append(list(args))
        return handler(calls)

    monkeypatch.setattr(download.asyncio, "create_subprocess_exec", fake_exec)
    return calls


async def test_download_skips_when_cooldown_active(make_settings, monkeypatch, tmp_path):
    settings = make_settings()
    download.mark_bot_block(settings)

    async def boom(*args, **kwargs):  # pragma: no cover - must not run
        raise AssertionError("subprocess must not be spawned during cooldown")

    monkeypatch.setattr(download.asyncio, "create_subprocess_exec", boom)

    result = await download.download_and_convert(tmp_path / "dest", "https://youtu.be/x", settings)
    assert result is None


async def test_download_success_returns_ogg_and_clears_block(make_settings, monkeypatch, tmp_path):
    settings = make_settings()
    download.mark_bot_block(settings)  # an expired flag must be cleared on success
    stale = time.time() - settings.botblock_cooldown - 1
    os.utime(settings.botblock_flag, (stale, stale))
    assert download.cooldown_active(settings) is False

    dest = tmp_path / "dest"
    dest.mkdir()
    produced = dest / "song.opus"
    produced.write_bytes(b"audio")

    calls = _patch_exec(
        monkeypatch,
        lambda _calls: FakeProcess(0, stdout=(str(produced) + "\n").encode()),
    )

    result = await download.download_and_convert(dest, "https://youtu.be/x", settings)

    assert result == str(dest / "song.ogg")
    assert (dest / "song.ogg").exists()
    assert not produced.exists()
    assert not settings.botblock_flag.exists()
    assert download.cooldown_active(settings) is False
    assert len(calls) == 1
    assert "--ffmpeg-location" not in calls[0]


async def test_download_passes_ffmpeg_location(make_settings, monkeypatch, tmp_path):
    settings = make_settings(ffmpeg_location="/usr/bin/ffmpeg")
    dest = tmp_path / "dest"
    dest.mkdir()
    produced = dest / "song.opus"
    produced.write_bytes(b"audio")

    calls = _patch_exec(
        monkeypatch,
        lambda _calls: FakeProcess(0, stdout=(str(produced) + "\n").encode()),
    )

    await download.download_and_convert(dest, "https://youtu.be/x", settings)

    idx = calls[0].index("--ffmpeg-location")
    assert calls[0][idx + 1] == "/usr/bin/ffmpeg"


async def test_download_passes_existing_cookies(make_settings, monkeypatch, tmp_path):
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    settings = make_settings(cookies_file=cookies)
    dest = tmp_path / "dest"
    dest.mkdir()
    produced = dest / "song.opus"
    produced.write_bytes(b"audio")

    calls = _patch_exec(
        monkeypatch,
        lambda _calls: FakeProcess(0, stdout=(str(produced) + "\n").encode()),
    )

    await download.download_and_convert(dest, "https://youtu.be/x", settings)
    assert "--cookies" in calls[0]
    assert str(cookies) in calls[0]


async def test_download_omits_missing_cookies(make_settings, monkeypatch, tmp_path):
    settings = make_settings(cookies_file=tmp_path / "absent.txt")
    dest = tmp_path / "dest"
    dest.mkdir()
    produced = dest / "song.opus"
    produced.write_bytes(b"audio")

    calls = _patch_exec(
        monkeypatch,
        lambda _calls: FakeProcess(0, stdout=(str(produced) + "\n").encode()),
    )

    await download.download_and_convert(dest, "https://youtu.be/x", settings)
    assert "--cookies" not in calls[0]


async def test_download_bot_block_marks_flag(make_settings, monkeypatch, tmp_path):
    settings = make_settings()
    monkeypatch.setattr(download.random, "uniform", lambda a, b: 0.0)

    _patch_exec(
        monkeypatch,
        lambda _calls: FakeProcess(1, stderr=b"ERROR: Sign in to confirm you're not a bot"),
    )

    result = await download.download_and_convert(tmp_path / "dest", "https://youtu.be/x", settings)
    assert result is None
    assert download.cooldown_active(settings) is True


async def test_download_generic_error_returns_none_without_flag(
    make_settings, monkeypatch, tmp_path
):
    settings = make_settings()
    monkeypatch.setattr(download.random, "uniform", lambda a, b: 0.0)

    _patch_exec(monkeypatch, lambda _calls: FakeProcess(1, stderr=b"ERROR: HTTP Error 403"))

    result = await download.download_and_convert(tmp_path / "dest", "https://youtu.be/x", settings)
    assert result is None
    assert download.cooldown_active(settings) is False


async def test_download_recovers_on_second_client(make_settings, monkeypatch, tmp_path):
    settings = make_settings()
    monkeypatch.setattr(download.random, "uniform", lambda a, b: 0.0)

    dest = tmp_path / "dest"
    dest.mkdir()
    produced = dest / "song.opus"
    produced.write_bytes(b"audio")

    def handler(calls):
        if len(calls) == 1:
            return FakeProcess(1, stderr=b"ERROR: Sign in to confirm you're not a bot")
        return FakeProcess(0, stdout=(str(produced) + "\n").encode())

    calls = _patch_exec(monkeypatch, handler)

    result = await download.download_and_convert(dest, "https://youtu.be/x", settings)
    assert result == str(dest / "song.ogg")
    assert len(calls) == 2
    assert download.cooldown_active(settings) is False


async def test_download_returns_none_when_no_audio_found(make_settings, monkeypatch, tmp_path):
    settings = make_settings()
    dest = tmp_path / "dest"
    dest.mkdir()

    _patch_exec(monkeypatch, lambda _calls: FakeProcess(0, stdout=b""))

    result = await download.download_and_convert(dest, "https://youtu.be/x", settings)
    assert result is None


async def test_download_spawn_oserror_returns_none(make_settings, monkeypatch, tmp_path):
    settings = make_settings()

    async def boom(*args, **kwargs):
        raise OSError("cannot spawn")

    monkeypatch.setattr(download.asyncio, "create_subprocess_exec", boom)

    result = await download.download_and_convert(tmp_path / "dest", "https://youtu.be/x", settings)
    assert result is None
