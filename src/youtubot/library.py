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

#: Минимальная длина нормы-подсказки из ``known.txt``: короткие имена вроде «ай»
#: слишком легко «влезают» в чужие названия - такую подсказку не доверяем
#: (лучше лишний раз скачать, чем подставить чужой файл).
_MIN_HINT_LEN = 4
#: Минимальная длина для нечёткого (подстрочного) сравнения названий. Требуется
#: И у названия, И у кандидата: иначе «ай» ∈ «трогай» ложно решает «уже есть».
_MIN_FUZZY_LEN = 10


def _matches_noise_word(token: str) -> bool:
    """Токен - шумовое слово из существующих списков (точное/основа/слово-год)."""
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
    """Оставляет только буквы, цифры и пробелы (эмодзи/символы/пунктуация - вон)."""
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
    осталось, берём «буквы+цифры+пробелы» исходной строки - защита от пустой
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


def load_known(
    music_dir: str | Path, known_filename: str = "known.txt"
) -> tuple[dict[str, str], set[str], bool]:
    """Читает ``known.txt``: ``(ids, нормы, v2)``.

    Поддерживает обе формы строки:

    - legacy: ``нормализованное название``;
    - v2 (первая строка ``#v2``): ``video_id|название``.

    ``ids`` - ``{video_id: норма}``: норма - это имя ЛОКАЛЬНОГО файла клиента.
    По ней сервер кладёт в манифест подсказку (4-е поле), чтобы клиент сыграл
    уже имеющийся трек с диска, даже если YouTube-название локализовано иначе.

    ``v2`` - клиент понимает манифест с ``id``/``длительностью``/подсказкой; по
    нему сервер решает, каким форматом писать ``playlist.txt``. Флаг не зависит
    от того, был ли id хотя бы у одной строки: маркер шлёт новый клиент всегда.
    """
    known_file = Path(music_dir) / known_filename
    ids: dict[str, str] = {}
    norms: set[str] = set()
    v2 = False
    try:
        with open(known_file, encoding="utf-8") as fh:
            for line in fh:
                raw = line.strip()
                if not raw:
                    continue
                if raw.startswith("#"):
                    if raw.lower() == "#v2":
                        v2 = True
                    continue
                header, _, tail = raw.partition("|")
                if tail:
                    video_id = header.strip()
                    norm = normalize_title(tail)
                    if video_id and norm:
                        ids[video_id] = norm
                else:
                    norm = normalize_title(raw)
                if norm:  # пустая норма сделала бы "" in n истинным
                    norms.add(norm)
    except FileNotFoundError:
        return {}, set(), v2
    except OSError as exc:
        log.warning("known.txt не прочитан (%s): %s", music_dir, exc)
        return {}, set(), v2
    return ids, norms, v2


def known_norm(
    title: str,
    video_id: str | None,
    known_ids: dict[str, str],
    known: set[str],
) -> str:
    """Норма ЛОКАЛЬНОГО файла клиента для уже известного трека (``""`` - нет).

    Сначала по ``video_id`` (точная пара из ``known.txt`` v2), затем по названию:
    точное совпадение нормы или вхождение (та же логика, что у :func:`is_known`).
    """
    if video_id:
        hint = known_ids.get(str(video_id))
        if hint and len(hint) >= _MIN_HINT_LEN:
            return hint
    normalised = normalize_title(title)
    if not normalised:
        return ""
    if normalised in known:
        return normalised
    if len(normalised) >= _MIN_FUZZY_LEN:
        for candidate in known:
            if len(candidate) < _MIN_FUZZY_LEN:
                continue
            if normalised in candidate or candidate in normalised:
                return candidate
    return ""


def load_known_titles(music_dir: str | Path, known_filename: str = "known.txt") -> set[str]:
    """Читает ``known.txt`` из ``music_dir`` как множество нормализованных названий."""
    _ids, norms, _v2 = load_known(music_dir, known_filename)
    return norms


def is_known_id(video_id: str | None, known_ids: dict[str, str] | set[str]) -> bool:
    """Есть ли видео-id клиента среди известных (стабильный дедуп без названий)."""
    return bool(video_id) and str(video_id) in known_ids


def is_known(title: str, known: set[str]) -> bool:
    """Точное совпадение или вхождение (ловит варианты вида "… (LIVE …)")."""
    normalised = normalize_title(title)
    if not normalised:
        return False
    if normalised in known:
        return True
    if len(normalised) >= _MIN_FUZZY_LEN:
        for candidate in known:
            if len(candidate) < _MIN_FUZZY_LEN:
                continue
            if normalised in candidate or candidate in normalised:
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


def format_manifest_entries(entries: list[tuple]) -> str:
    """Манифест v2: ``название<TAB>video_id<TAB>длительность[<TAB>норма_клиента]``.

    Нужен клиенту, чтобы запомнить стабильный ``id`` трека и дальше отсекать
    его без сравнения локализованных названий. 4-е поле (необязательное) -
    подсказка для пунктов, которые УЖЕ есть в библиотеке клиента: нормализованное
    имя локального файла; по нему клиент играет пункт с диска. Пустые поля
    допустимы.
    """
    lines = []
    for entry in entries:
        stem = entry[0] if len(entry) > 0 else ""
        video_id = entry[1] if len(entry) > 1 else ""
        duration = entry[2] if len(entry) > 2 else ""
        hint = entry[3] if len(entry) > 3 else ""
        name = str(stem).strip()
        if not name:
            continue
        line = f"{name}\t{str(video_id or '').strip()}\t{str(duration or '').strip()}"
        hint = str(hint or "").strip()
        if hint:
            line = f"{line}\t{hint}"
        lines.append(line)
    return "\n".join(lines) + ("\n" if lines else "")
