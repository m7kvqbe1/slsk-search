import pytest

from slsk_search.queries import normalise_query, parse_queries


def test_parse_queries_skips_blanks_comments_and_duplicates():
    text = "# my list\nArtist - Title\n\n  Other Artist - Song  \nArtist - Title\n"

    assert parse_queries(text) == ["Artist - Title", "Other Artist - Song"]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Artist - Title", "Artist Title"),
        ("Jay-Z - 99 Problems", "Jay-Z 99 Problems"),
        ("  spaced   out  ", "spaced out"),
        ("Album (2020) [FLAC]", "Album (2020) [FLAC]"),
        ("— & —", ""),
    ],
)
def test_normalise_query_drops_terms_without_word_characters(query, expected):
    assert normalise_query(query) == expected
