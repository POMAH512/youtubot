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
_BRACKET_RE = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")
_NON_WORD_RE = re.compile(r"[^\w\s]+", re.UNICODE)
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


def _strip_noise_tokens(text: str) -> str:
    out = []
    for token in text.split():
        if _YEAR_RE.fullmatch(token):
            continue
        if token in _NOISE_EXACT or token in _YEAR_WORDS:
            continue
        if any(token.startswith(stem) for stem in _NOISE_STEMS):
            continue
        out.append(token)
    return " ".join(out)


def normalize_title(title: str) -> str:
    """Приводит к нижнему регистру, убирает шум в скобках, годы и шумовые слова."""
    text = (title or "").lower()
    text = _BRACKET_RE.sub(" ", text)
    for sep in ("•", "@"):
        if sep in text:
            text = text.split(sep, 1)[0]
    text = _NON_WORD_RE.sub(" ", text)
    text = _strip_noise_tokens(text)
    return _SPACES_RE.sub(" ", text).strip()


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
