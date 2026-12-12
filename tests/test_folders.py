import pytest
from factories import file_data, search_result

from slsk_search.folders import rank_folders, split_remote_path
from slsk_search.releases import parse_release

RELEASE = parse_release("Burial - Kindred EP")


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("@@music\\Burial\\Kindred\\01 Kindred.flac", ("@@music\\Burial\\Kindred", "01 Kindred.flac")),
        ("music/Burial/01.mp3", ("music/Burial", "01.mp3")),
        ("loose.mp3", ("", "loose.mp3")),
    ],
)
def test_split_remote_path(path, expected):
    assert split_remote_path(path) == expected


def folder_ids(candidates):
    return [(candidate.username, candidate.folder) for candidate in candidates]


def test_groups_audio_files_by_folder_and_ignores_other_files():
    results = [
        search_result(
            "alice",
            [
                file_data("@@a\\Burial - Kindred EP\\02 Loner.mp3", bitrate=320),
                file_data("@@a\\Burial - Kindred EP\\01 Kindred.mp3", bitrate=320),
                file_data("@@a\\Burial - Kindred EP\\cover.jpg"),
            ],
        )
    ]

    [candidate] = rank_folders(RELEASE, results)

    assert candidate.folder == "@@a\\Burial - Kindred EP"
    assert [file.name for file in candidate.files] == ["01 Kindred.mp3", "02 Loner.mp3"]
    assert (candidate.tracks, candidate.extension, candidate.bitrate) == (2, "mp3", 320)


def test_drops_folders_whose_path_lacks_the_release_terms():
    results = [
        search_result("alice", [file_data("@@a\\Burial\\Untrue\\Kindred EP remix.mp3")]),
        search_result("bob", [file_data("@@b\\Burial\\Kindred EP [2012]\\01.flac")]),
    ]

    assert folder_ids(rank_folders(RELEASE, results)) == [("bob", "@@b\\Burial\\Kindred EP [2012]")]


def kindred(username, names, **kwargs):
    return search_result(
        username, [file_data(f"@@{username}\\Burial - Kindred EP\\{name}") for name in names], **kwargs
    )


def test_ranks_free_slots_then_track_count_then_lossless():
    results = [
        kindred("busy", ["1.flac", "2.flac", "3.flac"], has_free_slots=False),
        kindred("lossy", ["1.mp3", "2.mp3", "3.mp3"]),
        kindred("partial", ["1.flac"]),
        kindred("complete", ["1.flac", "2.flac", "3.flac"]),
    ]

    assert [c.username for c in rank_folders(RELEASE, results)] == ["complete", "lossy", "partial", "busy"]


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"formats": ("mp3",)}, ["lossy"]),
        ({"formats": ("mp3", "flac")}, ["lossy", "complete"]),
        ({"limit": 1}, ["complete"]),
    ],
)
def test_applies_format_preferences_and_limit(kwargs, expected):
    results = [kindred("lossy", ["1.mp3"]), kindred("complete", ["1.flac"])]

    assert [c.username for c in rank_folders(RELEASE, results, **kwargs)] == expected


def test_min_bitrate_drops_low_quality_folders_but_keeps_unknown_bitrate():
    results = [
        search_result("low", [file_data("@@low\\Burial - Kindred EP\\1.mp3", bitrate=128)]),
        search_result("unknown", [file_data("@@unknown\\Burial - Kindred EP\\1.flac")]),
    ]

    assert [c.username for c in rank_folders(RELEASE, results, min_bitrate=256)] == ["unknown"]
