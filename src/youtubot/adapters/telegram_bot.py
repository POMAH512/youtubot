"""Адаптер Telegram-бота.

Тонкий слой над ядром: пользователь отправляет запрос, бот ищет на YouTube,
предлагает выбрать, сколько треков отправить (inline-кнопки), и доставляет их
как аудио Opus с обложками. Очереди на каждого пользователя изолируют
параллельных пользователей.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import re
import shutil
import time
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InputFile, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from ..config import PROJECT_ROOT, get_settings
from ..download import download_and_convert, get_metadata
from ..search import get_playlist, get_track_info, get_youtube_mix_playlist

log = logging.getLogger(__name__)

_settings = get_settings()
_DOWNLOADS_DIR = _settings.downloads_dir
_COVER_PLACEHOLDER = PROJECT_ROOT / "cover.jpg"

#: user_id -> список корутин ожидающих запросов
user_queues: dict[int, list] = {}

_CLEAN_TITLE_RE = re.compile(
    r"\s*(official|video|music|lyric|audio|трек|track|full|hd|клип|оригинальный|"
    r"ролик|смотреть|show|mv|live|версия|version|remix|cover|кавер|lyrics|текст|"
    r"премьера|premiere|\d{4}|неизвестный\s*(исполнитель|артист)|"
    r"unknown\s*(artist|performer))\s*|[^\w\sа-яА-ЯёЁ\-_.]",
    re.IGNORECASE,
)


def _find_cover(audio_path: Path) -> Path | None:
    """yt-dlp пишет обложку рядом с аудио с тем же базовым именем."""
    parent = audio_path.parent
    stem = audio_path.stem
    for ext in (".jpg", ".webp", ".png"):
        candidate = parent / f"{stem}{ext}"
        if candidate.exists():
            return candidate
    return None


async def safe_send_audio(
    context: ContextTypes.DEFAULT_TYPE, chat_id: int, file_path: Path
) -> bool:
    """Отправляет аудиофайл с названием/исполнителем/длительностью и обложкой."""
    try:
        metadata = await asyncio.to_thread(get_metadata, file_path)
        title = file_path.stem[:64]
        artist = "-"
        if " - " in title:
            artist, title = title.split(" - ", 1)
            artist, title = artist[:64], title[:64]

        duration = int(float(metadata.get("format", {}).get("duration", 0)))
        cover = _find_cover(file_path) or (
            _COVER_PLACEHOLDER if _COVER_PLACEHOLDER.exists() else None
        )

        with open(file_path, "rb") as audio:
            kwargs: dict = {
                "chat_id": chat_id,
                "audio": InputFile(audio, filename=f"{title[:50]}.ogg"),
                "title": title,
                "performer": artist,
                "duration": duration,
            }
            if cover is not None:
                with open(cover, "rb") as cover_file:
                    kwargs["thumbnail"] = InputFile(cover_file, filename="cover.jpg")
                    await context.bot.send_audio(**kwargs)
            else:
                await context.bot.send_audio(**kwargs)
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("send_audio failed: %s", exc)
        return False


async def _process_user_queue(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> None:
    while user_queues.get(user_id):
        task = user_queues[user_id][0]
        try:
            await task
        except Exception as exc:  # noqa: BLE001
            log.warning("queued task failed for %s: %s", user_id, exc)
            await context.bot.send_message(
                chat_id=user_id, text="⚠️ Произошла ошибка при обработке вашего запроса"
            )
        finally:
            if user_queues.get(user_id):
                user_queues[user_id].pop(0)


def _add_to_queue(user_id: int, coro, context: ContextTypes.DEFAULT_TYPE) -> None:
    queue = user_queues.setdefault(user_id, [])
    queue.append(coro)
    if len(queue) == 1:
        asyncio.ensure_future(_process_user_queue(user_id, context))


async def _send_tracks(
    user_id: int,
    chat_id: int,
    context: ContextTypes.DEFAULT_TYPE,
    tracks: list[dict],
    num_tracks: int,
) -> None:
    user_dir = _DOWNLOADS_DIR / f"{user_id}_{int(time.time())}"
    user_dir.mkdir(parents=True, exist_ok=True)
    try:
        for i, track in enumerate(tracks[:num_tracks]):
            if i > 0:
                await asyncio.sleep(random.uniform(3, 8))
            result = await download_and_convert(user_dir, track["url"], _settings)
            if not result:
                continue
            result_path = Path(result)
            cover = _find_cover(result_path)
            clean = _CLEAN_TITLE_RE.sub(" ", track["title"]).strip()[:100]
            final_path = user_dir / f"{clean or track['id']}.ogg"
            try:
                result_path.rename(final_path)
            except OSError:
                final_path = result_path
            if cover is not None:
                with contextlib.suppress(OSError):
                    cover.rename(final_path.with_suffix(".jpg"))
            if not await safe_send_audio(context, chat_id, final_path):
                continue
            final_path.unlink(missing_ok=True)
    finally:
        shutil.rmtree(user_dir, ignore_errors=True)


async def _button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    if query.data == "cancel":
        await query.edit_message_text("❌ Действие отменено")
        return
    try:
        num_tracks = int(query.data)
        tracks = context.user_data.get("playlist", [])
        await query.edit_message_text("🔄 Ваш запрос добавлен в очередь...")
        _add_to_queue(
            query.from_user.id,
            _send_tracks(query.from_user.id, query.message.chat_id, context, tracks, num_tracks),
            context,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("button handler failed: %s", exc)
        await query.edit_message_text("⚠️ Произошла ошибка")


async def _process_track(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.message.text
    user = update.effective_user
    log.info("query=%r from user %s", query, user.id if user else "?")
    track_url, track_title = await get_track_info(query)
    if not track_url or not track_title:
        await update.message.reply_text("Трек не найден.")
        return

    mix_url = get_youtube_mix_playlist(track_url)
    tracks = await get_playlist(mix_url, limit=30, max_duration=_settings.max_duration)
    if not tracks:
        await update.message.reply_text("Треки не найдены.")
        return

    context.user_data["playlist"] = tracks
    keyboard = [
        [
            InlineKeyboardButton("1", callback_data="1"),
            InlineKeyboardButton("5", callback_data="5"),
            InlineKeyboardButton("10", callback_data="10"),
            InlineKeyboardButton("20", callback_data="20"),
            InlineKeyboardButton("❌", callback_data="cancel"),
        ]
    ]
    await update.message.reply_text(
        f"🎵 Первый трек в плейлисте: {tracks[0]['title']}\n"
        "Выберите количество треков для отправки:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def _start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Привет! Я музыкальный бот.\n"
        "Отправь мне название трека или исполнителя, и я найду для тебя музыку.\n\n"
        "Команды:\n/help - справка\n/status - состояние бота"
    )


async def _help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "📌 Как пользоваться ботом:\n"
        "1. Отправь название трека или исполнителя\n"
        "2. Выбери количество треков из предложенных вариантов\n"
        "3. Получай музыку!\n\n"
        "Бот поддерживает параллельную обработку запросов от разных пользователей."
    )


async def _status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    total_tasks = sum(len(q) for q in user_queues.values())
    await update.message.reply_text(
        f"📊 Статус бота:\n"
        f"• Активных пользователей: {len(user_queues)}\n"
        f"• Задач в обработке: {total_tasks}"
    )


async def _echo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _process_track(update, context)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx на уровне INFO печатает полный URL запроса, включая токен бота
    # (…/bot<id>:<token>/getUpdates) - гасим, чтобы токен не утекал в логи.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    token = _settings.telegram_bot_token
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set")

    # Дефолтные таймауты PTB (read/write 5 с, media_write 20 с) слишком малы:
    # загрузка аудио на несколько МБ + ответ Telegram дают "Timed out".
    application = (
        Application.builder()
        .token(token)
        .connect_timeout(30)
        .read_timeout(120)
        .write_timeout(120)
        .media_write_timeout(300)
        .pool_timeout(60)
        .build()
    )
    application.add_handler(CommandHandler("start", _start))
    application.add_handler(CommandHandler("help", _help))
    application.add_handler(CommandHandler("status", _status))
    application.add_handler(CallbackQueryHandler(_button_handler))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, _echo))

    log.info("bot started")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
