from __future__ import annotations

from youtubot import download


class FakeProcess:
    def __init__(self, returncode=0, stdout=b"", stderr=b""):
        self.returncode = returncode
        self._stdout = stdout
        self._stderr = stderr

    async def communicate(self):
        return self._stdout, self._stderr


def _patch_exec(monkeypatch, handler):
    calls = []

    async def fake_exec(*args, **kwargs):
        calls.append(list(args))
        return handler(calls)

    monkeypatch.setattr(download.asyncio, "create_subprocess_exec", fake_exec)
    return calls


class _FlakyFlag:
    """A flag whose ``exists()`` succeeds but ``stat()`` raises OSError."""

    def exists(self):
        return True

    def stat(self):
        raise OSError("vanished")

    def unlink(self):  # pragma: no cover - not exercised
        pass

    def write_text(self, *args, **kwargs):  # pragma: no cover - not exercised
        pass


def test_cooldown_false_when_stat_raises(make_settings):
    settings = make_settings(botblock_flag=_FlakyFlag())
    assert download.cooldown_active(settings) is False


# --------------------------------------------------------------------------- #
# get_metadata
# --------------------------------------------------------------------------- #


def test_get_metadata_reads_ffprobe_json(make_settings, monkeypatch):
    settings = make_settings()
    captured: dict = {}

    class Result:
        stdout = '{"format": {"duration": "12.5"}}'

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return Result()

    monkeypatch.setattr(download.subprocess, "run", fake_run)

    meta = download.get_metadata("f.ogg", settings)

    assert meta == {"format": {"duration": "12.5"}}
    assert captured["cmd"][0] == settings.ffprobe_path
    assert captured["cmd"][-1] == "f.ogg"


def test_get_metadata_uses_default_settings(monkeypatch):
    captured: dict = {}

    class Result:
        stdout = "{}"

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return Result()

    monkeypatch.setattr(download.subprocess, "run", fake_run)

    assert download.get_metadata("f.ogg") == {}
    assert captured["cmd"][-1] == "f.ogg"


def test_get_metadata_invalid_json_returns_empty(make_settings, monkeypatch):
    settings = make_settings()

    class Result:
        stdout = "<not json>"

    monkeypatch.setattr(download.subprocess, "run", lambda *a, **k: Result())
    assert download.get_metadata("f.ogg", settings) == {}


def test_get_metadata_oserror_returns_empty(make_settings, monkeypatch):
    settings = make_settings()

    def boom(*args, **kwargs):
        raise OSError("ffprobe missing")

    monkeypatch.setattr(download.subprocess, "run", boom)
    assert download.get_metadata("f.ogg", settings) == {}


# --------------------------------------------------------------------------- #
# download_thumbnail
# --------------------------------------------------------------------------- #


async def test_download_thumbnail_returns_jpg(make_settings, monkeypatch, tmp_path):
    settings = make_settings()
    outdir = tmp_path / "out"
    outdir.mkdir()
    (outdir / "thumbnail.jpg").write_bytes(b"img")
    (outdir / "thumbnail.png").write_bytes(b"img")

    calls = _patch_exec(monkeypatch, lambda _c: FakeProcess(0))

    result = await download.download_thumbnail("https://youtu.be/x", outdir, settings)

    assert result == str(outdir / "thumbnail.jpg")
    assert calls[0][-1] == "https://youtu.be/x"


async def test_download_thumbnail_returns_webp_fallback(make_settings, monkeypatch, tmp_path):
    settings = make_settings()
    outdir = tmp_path / "out"
    outdir.mkdir()
    (outdir / "thumbnail.webp").write_bytes(b"img")

    _patch_exec(monkeypatch, lambda _c: FakeProcess(0))

    assert await download.download_thumbnail("u", outdir, settings) == str(
        outdir / "thumbnail.webp"
    )


async def test_download_thumbnail_none_when_no_file(make_settings, monkeypatch, tmp_path):
    settings = make_settings()
    outdir = tmp_path / "out"
    outdir.mkdir()

    _patch_exec(monkeypatch, lambda _c: FakeProcess(0))

    assert await download.download_thumbnail("u", outdir, settings) is None


async def test_download_thumbnail_oserror_returns_none(make_settings, monkeypatch, tmp_path):
    settings = make_settings()

    async def boom(*args, **kwargs):
        raise OSError("cannot spawn")

    monkeypatch.setattr(download.asyncio, "create_subprocess_exec", boom)

    assert await download.download_thumbnail("u", tmp_path, settings) is None


async def test_download_thumbnail_includes_cookies_and_ffmpeg(make_settings, monkeypatch, tmp_path):
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# cookies\n", encoding="utf-8")
    settings = make_settings(cookies_file=cookies, ffmpeg_location="/usr/bin/ffmpeg")
    outdir = tmp_path / "out"
    outdir.mkdir()
    (outdir / "thumbnail.jpg").write_bytes(b"img")

    calls = _patch_exec(monkeypatch, lambda _c: FakeProcess(0))

    await download.download_thumbnail("u", outdir, settings)

    cmd = calls[0]
    assert "--cookies" in cmd
    assert str(cookies) in cmd
    assert "--ffmpeg-location" in cmd


# --------------------------------------------------------------------------- #
# download_and_convert loop-exhaustion path
# --------------------------------------------------------------------------- #


async def test_download_no_clients_falls_through(make_settings, monkeypatch, tmp_path):
    settings = make_settings()
    monkeypatch.setattr(download, "_CLIENTS", ())

    async def boom(*args, **kwargs):  # pragma: no cover - must not run
        raise AssertionError("no subprocess expected")

    monkeypatch.setattr(download.asyncio, "create_subprocess_exec", boom)

    dest = tmp_path / "dest"
    result = await download.download_and_convert(dest, "https://youtu.be/x", settings)
    assert result is None
