from __future__ import annotations

import asyncio
import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("telegram")

telegram_bot = importlib.import_module("youtubot.adapters.telegram_bot")


@pytest.fixture(autouse=True)
def _clean_queues():
    telegram_bot.user_queues.clear()
    yield
    telegram_bot.user_queues.clear()


class FakeBot:
    def __init__(self):
        self.messages: list[tuple[int, str]] = []
        self.audios: list[dict] = []

    async def send_message(self, chat_id, text):
        self.messages.append((chat_id, text))

    async def send_audio(self, **kwargs):
        self.audios.append(kwargs)


class FakeContext:
    def __init__(self):
        self.bot = FakeBot()
        self.user_data: dict = {}


class FakeMessage:
    def __init__(self, text: str = "", chat_id: int = 0):
        self.text = text
        self.chat_id = chat_id
        self.replies: list[tuple[str, dict]] = []

    async def reply_text(self, text, **kwargs):
        self.replies.append((text, kwargs))


class FakeQuery:
    def __init__(self, data: str, user_id: int = 0, chat_id: int = 0):
        self.data = data
        self.from_user = SimpleNamespace(id=user_id)
        self.message = SimpleNamespace(chat_id=chat_id)
        self.answers = 0
        self.edits: list[str] = []

    async def answer(self):
        self.answers += 1

    async def edit_message_text(self, text, **kwargs):
        self.edits.append(text)


class FakeUpdate:
    def __init__(self, message=None, callback_query=None, effective_user=None):
        self.message = message
        self.callback_query = callback_query
        self.effective_user = effective_user


async def _drain(user_id):
    for _ in range(20):
        if not telegram_bot.user_queues.get(user_id):
            break
        await asyncio.sleep(0)


# --------------------------------------------------------------------------- #
# _process_user_queue
# --------------------------------------------------------------------------- #


async def test_process_queue_runs_tasks_in_order():
    context = FakeContext()
    order: list[str] = []

    async def first():
        order.append("first")

    async def second():
        order.append("second")

    telegram_bot.user_queues[1] = [first(), second()]

    await telegram_bot._process_user_queue(1, context)

    assert order == ["first", "second"]
    assert telegram_bot.user_queues.get(1) == []


async def test_process_queue_reports_error_and_continues():
    context = FakeContext()
    order: list[str] = []

    async def boom():
        order.append("boom")
        raise RuntimeError("nope")

    async def ok():
        order.append("ok")

    telegram_bot.user_queues[2] = [boom(), ok()]

    await telegram_bot._process_user_queue(2, context)

    assert order == ["boom", "ok"]
    assert context.bot.messages == [(2, "⚠️ Произошла ошибка при обработке вашего запроса")]
    assert telegram_bot.user_queues.get(2) == []


async def test_process_queue_empty_is_noop():
    context = FakeContext()

    await telegram_bot._process_user_queue(3, context)

    assert context.bot.messages == []
    assert telegram_bot.user_queues.get(3) is None


# --------------------------------------------------------------------------- #
# _add_to_queue
# --------------------------------------------------------------------------- #


async def test_add_to_queue_schedules_and_drains():
    context = FakeContext()
    order: list[str] = []

    async def job():
        order.append("job")

    async def job2():
        order.append("job2")

    telegram_bot._add_to_queue(4, job(), context)
    telegram_bot._add_to_queue(4, job2(), context)

    # Both coroutines are queued for the same user, only one worker scheduled.
    assert len(telegram_bot.user_queues[4]) == 2

    await _drain(4)

    assert order == ["job", "job2"]
    assert telegram_bot.user_queues.get(4) == []


async def test_add_to_queue_isolates_users():
    context = FakeContext()
    seen: list[int] = []

    async def job(uid):
        seen.append(uid)

    telegram_bot._add_to_queue(10, job(10), context)
    telegram_bot._add_to_queue(11, job(11), context)

    assert 10 in telegram_bot.user_queues
    assert 11 in telegram_bot.user_queues

    await _drain(10)
    await _drain(11)

    assert sorted(seen) == [10, 11]


async def test_process_queue_handles_external_clear():
    context = FakeContext()

    async def clears():
        telegram_bot.user_queues[5].clear()

    telegram_bot.user_queues[5] = [clears()]

    await telegram_bot._process_user_queue(5, context)

    assert telegram_bot.user_queues.get(5) == []


# --------------------------------------------------------------------------- #
# _find_cover
# --------------------------------------------------------------------------- #


def test_find_cover_returns_sibling(tmp_path):
    audio = tmp_path / "song.ogg"
    audio.write_bytes(b"a")
    cover = tmp_path / "song.jpg"
    cover.write_bytes(b"c")
    assert telegram_bot._find_cover(audio) == cover


def test_find_cover_none_when_absent(tmp_path):
    audio = tmp_path / "song.ogg"
    audio.write_bytes(b"a")
    assert telegram_bot._find_cover(audio) is None


# --------------------------------------------------------------------------- #
# safe_send_audio
# --------------------------------------------------------------------------- #


async def test_safe_send_audio_with_sibling_cover(monkeypatch, tmp_path):
    context = FakeContext()
    audio = tmp_path / "Artist - Song.ogg"
    audio.write_bytes(b"audio")
    (tmp_path / "Artist - Song.jpg").write_bytes(b"cover")
    monkeypatch.setattr(telegram_bot, "get_metadata", lambda _p: {"format": {"duration": "75.9"}})

    ok = await telegram_bot.safe_send_audio(context, 123, audio)

    assert ok is True
    sent = context.bot.audios[0]
    assert sent["chat_id"] == 123
    assert sent["performer"] == "Artist"
    assert sent["title"] == "Song"
    assert sent["duration"] == 75
    assert "thumbnail" in sent


async def test_safe_send_audio_uses_placeholder_cover(monkeypatch, tmp_path):
    context = FakeContext()
    audio = tmp_path / "song.ogg"
    audio.write_bytes(b"audio")
    placeholder = tmp_path / "cover.jpg"
    placeholder.write_bytes(b"cover")
    monkeypatch.setattr(telegram_bot, "_COVER_PLACEHOLDER", placeholder)
    monkeypatch.setattr(telegram_bot, "get_metadata", lambda _p: {})

    ok = await telegram_bot.safe_send_audio(context, 1, audio)

    assert ok is True
    assert "thumbnail" in context.bot.audios[0]
    assert context.bot.audios[0]["duration"] == 0


async def test_safe_send_audio_without_any_cover(monkeypatch, tmp_path):
    context = FakeContext()
    audio = tmp_path / "song.ogg"
    audio.write_bytes(b"audio")
    monkeypatch.setattr(telegram_bot, "_COVER_PLACEHOLDER", tmp_path / "missing.jpg")
    monkeypatch.setattr(telegram_bot, "get_metadata", lambda _p: {})

    ok = await telegram_bot.safe_send_audio(context, 1, audio)

    assert ok is True
    assert "thumbnail" not in context.bot.audios[0]


async def test_safe_send_audio_returns_false_on_error(monkeypatch, tmp_path):
    context = FakeContext()
    monkeypatch.setattr(telegram_bot, "get_metadata", lambda _p: {})

    assert await telegram_bot.safe_send_audio(context, 1, tmp_path / "missing.ogg") is False


# --------------------------------------------------------------------------- #
# _send_tracks
# --------------------------------------------------------------------------- #


async def test_send_tracks_renames_sends_and_cleans_up(monkeypatch, tmp_path, make_settings):
    context = FakeContext()
    downloads = tmp_path / "downloads"
    monkeypatch.setattr(telegram_bot, "_DOWNLOADS_DIR", downloads)
    monkeypatch.setattr(telegram_bot, "_settings", make_settings())
    monkeypatch.setattr(telegram_bot.random, "uniform", lambda a, b: 0.0)

    async def fake_download(user_dir, url, settings):
        path = Path(user_dir) / f"{url}.opus"
        path.write_bytes(b"audio")
        (Path(user_dir) / f"{url}.jpg").write_bytes(b"cover")
        return str(path)

    monkeypatch.setattr(telegram_bot, "download_and_convert", fake_download)

    sent: list[tuple[int, str]] = []

    async def fake_send_audio(_context, chat_id, path):
        sent.append((chat_id, path.name))
        return True

    monkeypatch.setattr(telegram_bot, "safe_send_audio", fake_send_audio)

    tracks = [{"id": "v1", "title": "Artist - Song (Official Video)", "url": "u1"}]
    await telegram_bot._send_tracks(7, 99, context, tracks, 1)

    assert sent == [(99, "Artist - Song.ogg")]
    assert downloads.exists()
    assert list(downloads.iterdir()) == []


async def test_send_tracks_handles_failures(monkeypatch, tmp_path, make_settings):
    context = FakeContext()
    downloads = tmp_path / "downloads"
    monkeypatch.setattr(telegram_bot, "_DOWNLOADS_DIR", downloads)
    monkeypatch.setattr(telegram_bot, "_settings", make_settings())
    monkeypatch.setattr(telegram_bot.random, "uniform", lambda a, b: 0.0)

    calls = {"n": 0}

    async def fake_download(user_dir, url, settings):
        calls["n"] += 1
        if calls["n"] == 1:
            return None  # skips this track
        path = Path(user_dir) / "b.ogg"
        path.write_bytes(b"audio")
        return str(path)

    monkeypatch.setattr(telegram_bot, "download_and_convert", fake_download)

    async def fake_send_audio(_context, chat_id, path):
        return False

    monkeypatch.setattr(telegram_bot, "safe_send_audio", fake_send_audio)

    tracks = [
        {"id": "a", "title": "A", "url": "ua"},
        {"id": "b", "title": "B", "url": "ub"},
    ]
    await telegram_bot._send_tracks(8, 1, context, tracks, 2)

    assert calls["n"] == 2
    assert list(downloads.iterdir()) == []


async def test_send_tracks_keeps_original_when_rename_fails(monkeypatch, tmp_path, make_settings):
    context = FakeContext()
    downloads = tmp_path / "downloads"
    monkeypatch.setattr(telegram_bot, "_DOWNLOADS_DIR", downloads)
    monkeypatch.setattr(telegram_bot, "_settings", make_settings())
    monkeypatch.setattr(telegram_bot.random, "uniform", lambda a, b: 0.0)

    async def fake_download(user_dir, url, settings):
        path = Path(user_dir) / "orig.ogg"
        path.write_bytes(b"audio")
        return str(path)

    monkeypatch.setattr(telegram_bot, "download_and_convert", fake_download)

    def deny_rename(self, *args, **kwargs):
        raise OSError("rename denied")

    monkeypatch.setattr(Path, "rename", deny_rename)

    sent: list[str] = []

    async def fake_send_audio(_context, _chat_id, path):
        sent.append(path.name)
        return True

    monkeypatch.setattr(telegram_bot, "safe_send_audio", fake_send_audio)

    tracks = [{"id": "x", "title": "Some Title", "url": "u"}]
    await telegram_bot._send_tracks(9, 1, context, tracks, 1)

    assert sent == ["orig.ogg"]


# --------------------------------------------------------------------------- #
# _button_handler
# --------------------------------------------------------------------------- #


async def test_button_handler_cancel():
    query = FakeQuery("cancel")
    update = FakeUpdate(callback_query=query)

    await telegram_bot._button_handler(update, FakeContext())

    assert query.answers == 1
    assert query.edits == ["❌ Действие отменено"]


async def test_button_handler_queues_tracks(monkeypatch):
    query = FakeQuery("5", user_id=42, chat_id=99)
    update = FakeUpdate(callback_query=query)
    context = FakeContext()
    context.user_data["playlist"] = [{"id": "a", "title": "A", "url": "u"}]

    added: list[int] = []

    def fake_add(user_id, coro, _context):
        added.append(user_id)
        coro.close()

    monkeypatch.setattr(telegram_bot, "_add_to_queue", fake_add)

    await telegram_bot._button_handler(update, context)

    assert query.edits == ["🔄 Ваш запрос добавлен в очередь..."]
    assert added == [42]


async def test_button_handler_bad_data_reports_error():
    query = FakeQuery("not-a-number")
    update = FakeUpdate(callback_query=query)

    await telegram_bot._button_handler(update, FakeContext())

    assert query.edits == ["⚠️ Произошла ошибка"]


# --------------------------------------------------------------------------- #
# _process_track / _start / _help / _status / _echo
# --------------------------------------------------------------------------- #


async def test_process_track_not_found(monkeypatch):
    message = FakeMessage(text="q")
    update = FakeUpdate(message=message, effective_user=SimpleNamespace(id=1))

    async def fake_info(_q):
        return None, None

    monkeypatch.setattr(telegram_bot, "get_track_info", fake_info)

    await telegram_bot._process_track(update, FakeContext())

    assert message.replies[0][0] == "Трек не найден."


async def test_process_track_no_tracks(monkeypatch):
    message = FakeMessage(text="q")
    # effective_user=None exercises the "?" logging branch.
    update = FakeUpdate(message=message, effective_user=None)

    async def fake_info(_q):
        return "url", "Title"

    async def fake_playlist(_url, limit=30, max_duration=420):
        return []

    monkeypatch.setattr(telegram_bot, "get_track_info", fake_info)
    monkeypatch.setattr(telegram_bot, "get_youtube_mix_playlist", lambda _u: "mix")
    monkeypatch.setattr(telegram_bot, "get_playlist", fake_playlist)

    await telegram_bot._process_track(update, FakeContext())

    assert message.replies[0][0] == "Треки не найдены."


async def test_process_track_success_sets_playlist(monkeypatch):
    message = FakeMessage(text="q")
    update = FakeUpdate(message=message, effective_user=SimpleNamespace(id=1))
    context = FakeContext()
    tracks = [{"title": "First", "url": "u"}]

    async def fake_info(_q):
        return "url", "Title"

    async def fake_playlist(_url, limit=30, max_duration=420):
        return tracks

    monkeypatch.setattr(telegram_bot, "get_track_info", fake_info)
    monkeypatch.setattr(telegram_bot, "get_youtube_mix_playlist", lambda _u: "mix")
    monkeypatch.setattr(telegram_bot, "get_playlist", fake_playlist)

    await telegram_bot._process_track(update, context)

    assert context.user_data["playlist"] == tracks
    text, kwargs = message.replies[0]
    assert "First" in text
    assert "reply_markup" in kwargs


async def test_start_help_status_and_echo(monkeypatch):
    context = FakeContext()
    message = FakeMessage(text="q")
    update = FakeUpdate(message=message, effective_user=SimpleNamespace(id=1))

    await telegram_bot._start(update, context)
    await telegram_bot._help(update, context)

    telegram_bot.user_queues[1] = [object()]
    telegram_bot.user_queues[2] = [object(), object()]
    await telegram_bot._status(update, context)
    status_text = message.replies[-1][0]
    assert "Активных пользователей: 2" in status_text
    assert "Задач в обработке: 3" in status_text

    echoed: list[bool] = []

    async def fake_process_track(_u, _c):
        echoed.append(True)

    monkeypatch.setattr(telegram_bot, "_process_track", fake_process_track)
    await telegram_bot._echo(update, context)
    assert echoed == [True]


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


def test_main_builds_application_and_polls(monkeypatch):
    added: list = []
    polled: list = []
    built: list = []

    class FakeApp:
        def add_handler(self, handler):
            added.append(handler)

        def run_polling(self, **kwargs):
            polled.append(kwargs)

    class FakeBuilder:
        def __init__(self):
            self.timeouts: dict = {}

        def __getattr__(self, name):
            def setter(value):
                self.timeouts[name] = value
                return self

            return setter

        def token(self, _token):
            return self

        def build(self):
            built.append(self.timeouts)
            return FakeApp()

    class FakeApplication:
        @staticmethod
        def builder():
            return FakeBuilder()

    monkeypatch.setattr(telegram_bot, "_settings", SimpleNamespace(telegram_bot_token="TOKEN"))
    monkeypatch.setattr(telegram_bot, "Application", FakeApplication)

    telegram_bot.main()

    assert len(added) == 5
    assert len(polled) == 1
    assert built[0]["read_timeout"] >= 30
    assert built[0]["media_write_timeout"] >= 60


def test_main_exits_without_token(monkeypatch):
    monkeypatch.setattr(telegram_bot, "_settings", SimpleNamespace(telegram_bot_token=None))

    with pytest.raises(SystemExit):
        telegram_bot.main()
