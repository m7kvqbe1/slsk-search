import pytest

from slsk_search.releases import parse_release, tokens


@pytest.mark.parametrize(
    ("line", "artist", "title", "query", "directory"),
    [
        ("Burial - Kindred EP", "Burial", "Kindred EP", "Burial Kindred EP", "Burial - Kindred EP"),
        ("A - B - C", "A", "B - C", "A B C", "A - B - C"),
        ("Untitled Thing", "", "Untitled Thing", "Untitled Thing", "Untitled Thing"),
        ("AC/DC - What: Now?", "AC/DC", "What: Now?", "AC/DC What: Now?", "AC_DC - What_ Now_"),
    ],
)
def test_parse_release(line, artist, title, query, directory):
    release = parse_release(line)

    assert (release.artist, release.title, release.query, release.directory_name) == (artist, title, query, directory)


def test_tokens_are_case_folded_words():
    assert tokens("Röyksopp - Melody A.M. (2001) [FLAC]") == {"röyksopp", "melody", "a", "m", "2001", "flac"}
