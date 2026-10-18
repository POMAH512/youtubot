"""Нормализация названий и сопоставление «известных треков».

``known.txt`` в музыкальной папке перечисляет треки, уже присутствующие в
локальной библиотеке. Названия с YouTube зашумлены ("(Official Video)",
"премьера 2025", "LIVE", …), поэтому перед сравнением мы их нормализуем.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)

_YEAR_RE = re.compile(r"(?:19|20)\d{2}")
_NUMBER_RE = re.compile(r"\d+")
_DURATION_RE = re.compile(r"\d+:\d+")
_BRACKET_RE = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")
_NON_WORD_RE = re.compile(r"[^\w\s]", re.UNICODE)
_SPACES_RE = re.compile(r"\s+")

#: Шумовые основы из названий YouTube (совпадение по префиксу).
_NOISE_STEMS = (
    "клип",
    "премьер",
    "качеств",
    "высок",
    "официальн",
    "ремастер",
    "видео",
    "музык",
    "аудио",
    "новинк",
    "трек",
    "premiere",
    "quality",
    "official",
    "remaster",
    "video",
    "music",
    "audio",
    "lyric",
    "skit",
    "feat",
    "clip",
    "mood",
    "live",
)
_NOISE_EXACT = frozenset({"hd", "hq", "4k", "ft", "re", "rec", "mv"})
_YEAR_WORDS = frozenset({"год", "года", "году", "годов", "годы", "г", "гг", "лет"})


def _matches_noise_word(token: str) -> bool:
    """Токен — шумовое слово из существующих списков (точное/основа/слово-год)."""
    return (
        token in _NOISE_EXACT
        or token in _YEAR_WORDS
        or any(token.startswith(stem) for stem in _NOISE_STEMS)
    )


def _is_noise_token(token: str) -> bool:
    """Шумен ли токен внутри скобочной группы: слово-шум / год / число / длительность."""
    return (
        _YEAR_RE.fullmatch(token) is not None
        or _NUMBER_RE.fullmatch(token) is not None
        or _DURATION_RE.fullmatch(token) is not None
        or _matches_noise_word(token)
    )


def _is_noise_only_group(content: str) -> bool:
    """True, только если КАЖДЫЙ токен группы шумный (тогда группу дропаем целиком)."""
    tokens = content.split()
    return all(_is_noise_token(tok) for tok in tokens)


def _strip_noise_tokens(text: str) -> str:
    out = []
    for token in text.split():
        if _YEAR_RE.fullmatch(token):
            continue
        if _matches_noise_word(token):
            continue
        out.append(token)
    return " ".join(out)


def _letters_digits_spaces(text: str) -> str:
    """Оставляет только буквы, цифры и пробелы (эмодзи/символы/пунктуация — вон)."""
    text = _NON_WORD_RE.sub(" ", text)
    text = text.replace("_", " ")
    return _SPACES_RE.sub(" ", text)


def normalize_title(title: str) -> str:
    """Консервативная нормализация названия (должна совпадать с клиентом-радио).

    Порядок: lower-case → скобочные группы ``(…)``/``[…]``/``{…}`` удаляются
    ЦЕЛИКОМ, только если состоят из шума (шумовые слова/годы/числа/длительности),
    иначе их внутренний текст сохраняется без скобок → обрезка хвоста после
    ``•``/``@`` → только буквы+цифры+пробелы → выкидывание шумовых токенов.

    Для непустого входа результат не пустой: если после чистки ничего не
    осталось, берём «буквы+цифры+пробелы» исходной строки — защита от пустой
    нормализованной формы, которая ломает дедуп (``"" in n`` истинно всегда).
    """
    original = (title or "").lower()
    if not original:
        return ""

    def _replace_bracket(match: re.Match[str]) -> str:
        inner = match.group(0)[1:-1]
        return " " if _is_noise_only_group(inner) else inner

    text = _BRACKET_RE.sub(_replace_bracket, original)
    for sep in ("•", "@"):
        if sep in text:
            text = text.split(sep, 1)[0]
    text = _letters_digits_spaces(text)
    result = _SPACES_RE.sub(" ", _strip_noise_tokens(text)).strip()
    if result:
        return result
    return _letters_digits_spaces(original).strip()


def load_known_titles(music_dir: str | Path, known_filename: str = "known.txt") -> set[str]:
    """Читает ``known.txt`` из ``music_dir`` как множество нормализованных названий."""
    known_file = Path(music_dir) / known_filename
    try:
        with open(known_file, encoding="utf-8") as fh:
            # Пропускаем записи с пустой нормализованной формой: пустой кандидат
            # сделал бы ``"" in n`` истинным для любого названия и испортил набор.
            return {n for line in fh if (n := normalize_title(line))}
    except FileNotFoundError:
        return set()
    except OSError as exc:
        log.warning("known.txt не прочитан (%s): %s", music_dir, exc)
        return set()


def is_known(title: str, known: set[str]) -> bool:
    """Точное совпадение или вхождение (ловит варианты вида "… (LIVE …)")."""
    normalised = normalize_title(title)
    if not normalised:
        return False
    if normalised in known:
        return True
    if len(normalised) >= 10:
        for candidate in known:
            if candidate and (normalised in candidate or candidate in normalised):
                return True
    return False


def format_manifest(titles: list[str]) -> str:
    """Строит манифест волны для одной папки (одно очищенное название на строку)."""
    lines = (title.replace("*", "").replace("_", " ").strip() for title in titles)
    return "\n".join(lines) + "\n"


def format_manifest_from_files(file_names: list[str]) -> str:
    """Манифест волны из РЕАЛЬНЫХ базовых имён скачанных файлов (по одному на строку).

    В отличие от :func:`format_manifest` ничего не «чистит»: клиент ищет эти
    имена на диске и сопоставляет их по ``normalize_title``, поэтому строка
    должна быть ровно тем базовым именем, что лежит в папке-канале.
    """
    lines = (str(name).strip() for name in file_names)
    return "\n".join(lines) + "\n"
