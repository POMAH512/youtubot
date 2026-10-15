from youtubot.library import format_manifest, is_known, load_known_titles, normalize_title


def test_normalize_strips_brackets_punctuation_and_case():
    assert normalize_title("Земфира — Хочешь? (Official Video)") == "земфира хочешь"


def test_normalize_removes_years_and_noise_words():
    assert normalize_title("Кино 1987 (премьера, 2024)") == "кино"
    assert normalize_title("КИНО | СПОКОЙНАЯ НОЧЬ [Live]") == "кино спокойная ночь"


def test_normalize_empty():
    assert normalize_title("") == ""
    assert normalize_title(None) == ""  # type: ignore[arg-type]


def test_is_known_exact_and_fuzzy():
    known = {normalize_title("Земфира — Хочешь? (Official Video)")}
    assert is_known("Земфира — Хочешь? (Official Video)", known)
    assert is_known("Земфира — Хочешь?", {"земфира хочешь официальный клип"})
    assert not is_known("Совсем другая песня", known)
    assert not is_known("", known)


def test_is_known_ignores_empty_candidate():
    # An empty normalized entry must not match every long title ("" in n == True).
    assert not is_known("Совсем другое длинное название", {""})


def test_load_known_titles_skips_empty_normalized(tmp_path):
    (tmp_path / "known.txt").write_text("@FILATOV\nЗемфира — Хочешь?\n", encoding="utf-8")
    known = load_known_titles(tmp_path)
    assert "" not in known
    assert normalize_title("Земфира — Хочешь?") in known


def test_format_manifest():
    assert format_manifest(["A*B", "C_D", "  E  "]) == "AB\nC D\nE\n"


def test_normalize_drops_exact_noise_and_year_words():
    assert normalize_title("Кино 4k hd года") == "кино"


def test_normalize_drops_noise_stem_prefixes():
    assert normalize_title("Кино клипмейкер") == "кино"


def test_load_known_titles_unreadable_returns_empty(tmp_path):
    # known.txt is a directory: open() raises OSError (not FileNotFoundError).
    (tmp_path / "known.txt").mkdir()
    assert load_known_titles(tmp_path) == set()
