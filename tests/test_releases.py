import pytest

from slsk_search.releases import ReleaseSpec, parse_items, parse_release, read_releases, tokens, words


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
    assert tokens("Röyksopp - Melody A.M. (2001) [FLAC]") == {"royksopp", "melody", "am", "2001", "flac"}


def test_words_join_dotted_initials_and_keep_order():
    assert words("Mac & B.G. - F.T.N.W.O. #4 N W, Vol. 2, Mr. C, 5.1398° N") == [
        "mac",
        "bg",
        "ftnwo",
        "4",
        "n",
        "w",
        "vol",
        "2",
        "mr",
        "c",
        "5",
        "1398",
        "n",
    ]


def test_parse_items_keeps_metadata_and_cleans_discogs_conventions():
    specs, problems = parse_items(
        [
            {"artist": ".g", "title": "Chicken Coma", "year": 2012, "label": "Real Tone Records", "catno": "RTR 061"},
            {"artist": "Burial (2)", "title": " Truant ", "year": 0, "catno": "none", "extra": True},
            {"artist": "Anton Zap*", "title": "Ain't Got Time", "year": None, "label": None},
        ]
    )

    assert specs == [
        ReleaseSpec(".g - Chicken Coma", ".g", "Chicken Coma", 2012, "Real Tone Records", "RTR 061"),
        ReleaseSpec("Burial - Truant", "Burial", "Truant"),
        ReleaseSpec("Anton Zap - Ain't Got Time", "Anton Zap", "Ain't Got Time"),
    ]
    assert problems == []


@pytest.mark.parametrize(
    ("item", "problem"),
    [
        ({"title": "X"}, "item 2: artist must be text"),
        ({"artist": "A", "title": " "}, "item 2: title must be text"),
        ({"artist": "A", "title": "X", "year": "2012"}, "item 2: year must be a whole number"),
        ({"artist": "A", "title": "X", "year": True}, "item 2: year must be a whole number"),
        ({"artist": "A", "title": "X", "catno": 61}, "item 2: catno must be text"),
        ("A - X", "item 2: not an object"),
        ({"artist": "#####", "title": "#####"}, "item 2: nothing to search for in artist or title"),
    ],
)
def test_parse_items_reports_invalid_items_and_keeps_the_rest(item, problem):
    specs, problems = parse_items([{"artist": "A", "title": "Fine"}, item])

    assert [spec.line for spec in specs] == ["A - Fine"]
    assert problems == [problem]


def test_parse_items_rejects_anything_but_a_list():
    with pytest.raises(ValueError, match="list"):
        parse_items({"artist": "A", "title": "X"})


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("wanted.json", '[{"artist": "A", "title": "One"}, {"artist": "B", "title": "Two"}]'),
        ("wanted.txt", "# list\nA - One\nB - Two\nA - One\n"),
        ("no-extension", '  [{"artist": "A", "title": "One"}, {"artist": "B", "title": "Two"}]'),
    ],
)
def test_read_releases_accepts_json_or_lines(tmp_path, name, content):
    path = tmp_path / name
    path.write_text(content)

    specs, problems = read_releases(path)

    assert [spec.line for spec in specs] == ["A - One", "B - Two"]
    assert problems == []


def test_read_releases_reports_broken_json(tmp_path):
    path = tmp_path / "wanted.json"
    path.write_text('[{"artist": "A",]')

    with pytest.raises(ValueError, match="not valid JSON"):
        read_releases(path)


def test_text_lines_with_nothing_to_search_for_are_reported(tmp_path):
    path = tmp_path / "wanted.txt"
    path.write_text("A - One\n*** - ***\n")

    specs, problems = read_releases(path)

    assert [spec.line for spec in specs] == ["A - One"]
    assert problems == ["nothing to search for in '*** - ***'"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Agnès - Jedi House EP", ["agnes", "jedi", "house", "ep"]),
        ("Âme - Rej", ["ame", "rej"]),
        ("Röyksopp / Ståle / Øyvind / Æther / Straße", ["royksopp", "stale", "oyvind", "aether", "strasse"]),
    ],
)
def test_words_ignore_accents(text, expected):
    assert words(text) == expected


@pytest.mark.parametrize(
    ("line", "queries"),
    [
        ("Burial - Kindred", ["Burial Kindred"]),
        ("Burial - Kindred EP", ["Burial Kindred EP", "Burial Kindred"]),
        ("AJ Sound - The Block E.P.", ["AJ Sound The Block E.P.", "AJ Sound The Block"]),
        (
            "Adam Marshall / Matt Maaskant - Vamp / Outside The Cave",
            ["Adam Marshall Matt Maaskant Vamp Outside The Cave", "Adam Marshall Vamp"],
        ),
        (
            "Behind The Groove Ft Carla Prather - What You Gonna Do About It?",
            [
                "Behind The Groove Ft Carla Prather What You Gonna Do About It?",
                "Behind The Groove What You Gonna Do About It?",
            ],
        ),
        (
            "Ben Jenkins, Adam Arthur, Jackson Lee - Memphis Trax",
            ["Ben Jenkins, Adam Arthur, Jackson Lee Memphis Trax", "Ben Jenkins Memphis Trax"],
        ),
        (
            "2nd Shift - Somethin' Else (Remixes by Derrick Carter & Freaks)",
            ["2nd Shift Somethin' Else (Remixes by Derrick Carter Freaks)", "2nd Shift Somethin' Else"],
        ),
        ("Cassandra Wilson - Vodou EP (Pt. 1 & 2)", ["Cassandra Wilson Vodou EP (Pt. 1 2)", "Cassandra Wilson Vodou"]),
        ("Various - 7S Collective", ["Various 7S Collective", "7S Collective"]),
        ("Unknown Artist - Running Up That Hill", ["Unknown Artist Running Up That Hill", "Running Up That Hill"]),
    ],
)
def test_a_release_has_a_core_wording_to_search_for_as_well(line, queries):
    assert parse_release(line).queries == queries


@pytest.mark.parametrize(
    ("catno", "extra"),
    [
        ("LMN 009", ["LMN009"]),
        ("LMN05, LMN005", ["LMN05", "LMN005"]),
        ("LMN 009, LMN 009-ST1", ["LMN009", "LMN009ST1"]),
        ("LMN 009, KO-16", ["LMN009"]),
        ("HBR025", ["HBR025"]),
        ("LUMEN LTDX9", ["LUMENLTDX9"]),
        ("KO-16", []),
        ("12345", []),
        ("Lumen", []),
        (None, []),
    ],
)
def test_a_distinctive_catalogue_number_is_searched_for_as_well(catno, extra):
    release = ReleaseSpec("Kit Arlo - Night Swim", "Kit Arlo", "Night Swim", catno=catno)
    assert release.queries == ["Kit Arlo Night Swim", *extra]


def test_a_catalogue_number_title_is_not_searched_for_twice():
    release = ReleaseSpec("Kit Arlo - LMN009", "Kit Arlo", "LMN009", catno="LMN009")
    assert release.queries == ["Kit Arlo LMN009"]
