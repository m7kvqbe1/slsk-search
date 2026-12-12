import pytest
from factories import file_data, search_result

from slsk_search.matches import Criteria, file_extension, rank, to_matches


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("@@music\\Artist\\Album\\01 Track.FLAC", "flac"),
        ("music/Artist/01 Track.mp3", "mp3"),
        ("music\\Artist\\no-extension", ""),
    ],
)
def test_file_extension(path, expected):
    assert file_extension(path) == expected


def test_to_matches_flattens_results_and_reads_attributes():
    results = [
        search_result("alice", [file_data("@@a\\Artist\\01 Song.mp3", bitrate=320)], queue_size=2),
        search_result("bob", [file_data("@@b\\Song.flac"), file_data("@@b\\Song.ogg")]),
    ]

    matches = to_matches(results)

    assert [(m.username, m.filename, m.extension, m.bitrate, m.queue_size) for m in matches] == [
        ("alice", "01 Song.mp3", "mp3", 320, 2),
        ("bob", "Song.flac", "flac", None, 0),
        ("bob", "Song.ogg", "ogg", None, 0),
    ]


def filenames(matches):
    return [match.filename for match in matches]


def test_rank_prefers_free_slots_then_bitrate_then_queue_then_speed():
    matches = to_matches(
        [
            search_result("queued", [file_data("queued.mp3", bitrate=320)], has_free_slots=False),
            search_result("low", [file_data("low.mp3", bitrate=128)]),
            search_result("long-queue", [file_data("long-queue.mp3", bitrate=320)], queue_size=5),
            search_result("slow", [file_data("slow.mp3", bitrate=320)], avg_speed=10),
            search_result("fast", [file_data("fast.mp3", bitrate=320)], avg_speed=900_000),
        ]
    )

    assert filenames(rank(matches, Criteria())) == ["fast.mp3", "slow.mp3", "long-queue.mp3", "low.mp3", "queued.mp3"]


def test_rank_puts_lossless_ahead_of_lossy_when_no_preference_given():
    matches = to_matches([search_result("u", [file_data("a.mp3", bitrate=320), file_data("a.flac")])])

    assert filenames(rank(matches, Criteria())) == ["a.flac", "a.mp3"]


def test_rank_orders_by_format_preference_ahead_of_bitrate():
    matches = to_matches([search_result("u", [file_data("a.mp3", bitrate=320), file_data("a.flac", bitrate=900)])])

    assert filenames(rank(matches, Criteria(formats=("mp3", "flac")))) == ["a.mp3", "a.flac"]


@pytest.mark.parametrize(
    ("criteria", "expected"),
    [
        (Criteria(formats=("flac",)), ["a.flac"]),
        (Criteria(min_bitrate=256), ["a.flac", "b.mp3"]),
        (Criteria(free_slots_only=True), ["a.flac", "c.mp3"]),
        (Criteria(limit=1), ["a.flac"]),
    ],
)
def test_rank_applies_criteria(criteria, expected):
    matches = to_matches(
        [
            search_result("free", [file_data("a.flac"), file_data("c.mp3", bitrate=128)]),
            search_result("busy", [file_data("b.mp3", bitrate=320)], has_free_slots=False),
        ]
    )

    assert filenames(rank(matches, criteria)) == expected
