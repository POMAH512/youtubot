from youtubot.urls import get_youtube_mix_playlist, pick_video


def test_mix_from_watch_url():
    assert (
        get_youtube_mix_playlist("https://www.youtube.com/watch?v=abc123")
        == "https://www.youtube.com/watch?v=abc123&list=RDabc123"
    )


def test_mix_from_short_url():
    assert (
        get_youtube_mix_playlist("https://youtu.be/xyz789")
        == "https://www.youtube.com/watch?v=xyz789&list=RDxyz789"
    )


def test_mix_from_url_with_extra_params():
    assert (
        get_youtube_mix_playlist("https://www.youtube.com/watch?v=abc123&t=42")
        == "https://www.youtube.com/watch?v=abc123&list=RDabc123"
    )


def test_pick_video_skips_channel_and_playlist():
    entries = [
        {
            "id": "UCA_jfhUc3VTeMX021QEhBAQ",
            "url": "https://www.youtube.com/channel/UCA",
            "title": "Artist",
        },
        {
            "id": "PLabcdefghijkl",
            "url": "https://www.youtube.com/playlist?list=PL",
            "title": "Mix",
        },
        {
            "id": "dQw4w9WgXcQ",
            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "title": "Song",
        },
    ]
    assert pick_video(entries) == (
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "Song",
    )


def test_pick_video_builds_url_from_video_id():
    entries = [{"id": "dQw4w9WgXcQ", "url": "", "title": "Song"}]
    assert pick_video(entries) == ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "Song")


def test_pick_video_none():
    assert pick_video([]) == (None, None)
    assert pick_video([{"id": "UCA_jfhUc3VTeMX021QEhBAQ"}]) == (None, None)


def test_pick_video_skips_falsy_and_idless_entries():
    entries = [None, {}, {"title": "no id"}, {"id": "dQw4w9WgXcQ", "title": "Song"}]
    assert pick_video(entries) == ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "Song")
