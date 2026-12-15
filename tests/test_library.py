import pytest

from youtubot.library import (
    format_manifest,
    format_manifest_from_files,
    is_known,
    known_norm,
    load_known_titles,
    normalize_title,
)


def test_normalize_strips_brackets_punctuation_and_case():
    assert normalize_title("Земфира - Хочешь? (Official Video)") == "земфира хочешь"


@pytest.mark.parametrize("dash", ["-", "\u2013", "\u2014", "\u2011"])
def test_normalize_handles_dash_variants(dash: str):
    assert normalize_title(f"Земфира {dash} Хочешь? (Official Video)") == "земфира хочешь"


def test_normalize_removes_years_and_noise_words():
    assert normalize_title("Кино 1987 (премьера, 2024)") == "кино"
    assert normalize_title("КИНО | СПОКОЙНАЯ НОЧЬ [Live]") == "кино спокойная ночь"


def test_normalize_empty():
    assert normalize_title("") == ""
    assert normalize_title(None) == ""  # type: ignore[arg-type]


def test_is_known_exact_and_fuzzy():
    known = {normalize_title("Земфира - Хочешь? (Official Video)")}
    assert is_known("Земфира - Хочешь? (Official Video)", known)
    assert is_known("Земфира - Хочешь?", {"земфира хочешь официальный клип"})
    assert not is_known("Совсем другая песня", known)
    assert not is_known("", known)


def test_is_known_ignores_empty_candidate():
    # An empty normalized entry must not match every long title ("" in n == True).
    assert not is_known("Совсем другое длинное название", {""})


def test_is_known_does_not_fuzzy_match_short_candidate():
    # «ай» - подстрока слова «трогай», но короткая норма не должна объявлять
    # длинное название «известным» (иначе сервер не скачивает заказанный трек).
    assert not is_known("группа БУТЫРКА - Не трогай осень", {"ай"})
    # Точное совпадение короткой нормы - по-прежнему валидно.
    assert is_known("АЙ", {"ай"})


def test_known_norm_does_not_fuzzy_match_short_candidate():
    assert known_norm("группа БУТЫРКА - Не трогай осень", None, {}, {"ай"}) == ""
    assert known_norm("АЙ", None, {}, {"ай"}) == "ай"


def test_known_norm_ignores_short_id_hint():
    # Короткая подсказка из чужого known.txt слишком легко «влезает» в названия.
    assert known_norm("Совсем другой трек", "VID1", {"VID1": "ай"}, set()) == ""


def test_load_known_titles_skips_empty_normalized(tmp_path):
    # "..." normalizes to "" and must be dropped; a real title is kept.
    (tmp_path / "known.txt").write_text("...\nЗемфира - Хочешь?\n", encoding="utf-8")
    known = load_known_titles(tmp_path)
    assert "" not in known
    assert normalize_title("Земфира - Хочешь?") in known


def test_format_manifest():
    assert format_manifest(["A*B", "C_D", "  E  "]) == "AB\nC D\nE\n"


def test_format_manifest_from_files_keeps_real_names():
    assert format_manifest_from_files(["Clean_Name_123", "Трек 2"]) == ("Clean_Name_123\nТрек 2\n")


def test_normalize_keeps_meaningful_bracket_text():
    # Not a noise word -> the inner text is kept (brackets removed).
    assert normalize_title("Песня (Remix)") == "песня remix"
    # Mixed group: keep the meaningful words, the noise token is stripped later.
    assert normalize_title("Song (Live at Wembley)") == "song at wembley"
    assert normalize_title("Song (feat. Guest)") == "song guest"


def test_normalize_drops_wholly_noise_brackets():
    assert normalize_title("Song (Official Video)") == "song"
    assert normalize_title("Song (Official Audio) [HD]") == "song"
    assert normalize_title("Song [2019]") == "song"
    assert normalize_title("Track (3:45)") == "track"


def test_normalize_removes_emoji_and_symbols():
    assert normalize_title("Кино - ❄️ Зима ❄️ (Official)") == "кино зима"


def test_normalize_keeps_letters_digits_and_spaces():
    assert normalize_title("Track_01 - Mix!") == "track 01 mix"


def test_normalize_never_empty_for_alphanumeric_input():
    for raw in ["Official Video", "(Official Video)", "LIVE", "4k", "HD", "@FILATOV"]:
        assert normalize_title(raw) != ""


def test_normalize_drops_exact_noise_and_year_words():
    assert normalize_title("Кино 4k hd года") == "кино"


def test_normalize_drops_noise_stem_prefixes():
    assert normalize_title("Кино клипмейкер") == "кино"


def test_load_known_titles_unreadable_returns_empty(tmp_path):
    # known.txt is a directory: open() raises OSError (not FileNotFoundError).
    (tmp_path / "known.txt").mkdir()
    assert load_known_titles(tmp_path) == set()
