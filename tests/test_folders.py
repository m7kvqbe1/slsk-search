import pytest
from factories import file_data, search_result

from slsk_search.folders import (
    FolderCandidate,
    FolderFile,
    mismatch,
    rank_folders,
    rejected_folders,
    single_format,
    skips_tracks,
    split_remote_path,
    stubs,
    to_folder_file,
)
from slsk_search.releases import ReleaseSpec, parse_release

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


def test_partial_folder_with_a_free_slot_ranks_below_complete_folders():
    results = [
        kindred("partial", ["02 Petrol.flac"]),
        kindred("busy", ["01.flac", "02.flac", "03.flac", "04.flac"], has_free_slots=False),
        kindred("queued", ["01.flac", "02.flac", "03.flac", "04.flac"], has_free_slots=False),
    ]

    assert [c.username for c in rank_folders(RELEASE, results)] == ["busy", "queued", "partial"]


def test_ranks_complete_folders_then_quality_then_free_slots():
    results = [
        kindred("busy", ["1.flac", "2.flac", "3.flac"], has_free_slots=False),
        kindred("lossy", ["1.mp3", "2.mp3", "3.mp3"]),
        kindred("partial", ["1.flac"]),
        kindred("complete", ["1.flac", "2.flac", "3.flac"]),
    ]

    assert [c.username for c in rank_folders(RELEASE, results)] == ["complete", "busy", "lossy", "partial"]


def encoded(username, bitrate, **kwargs):
    names = ("01 Kindred.mp3", "02 Loner.mp3")
    files = [file_data(f"@@{username}\\Burial - Kindred EP\\{name}", bitrate=bitrate) for name in names]
    return search_result(username, files, **kwargs)


def test_lossless_and_320_wait_in_a_queue_ahead_of_a_free_low_bitrate_copy():
    results = [
        encoded("free128", 128),
        kindred("queued_flac", ["01 Kindred.flac", "02 Loner.flac"], has_free_slots=False),
        encoded("queued320", 320, has_free_slots=False),
        encoded("free320", 320),
    ]

    assert [c.username for c in rank_folders(RELEASE, results)] == ["free320", "queued_flac", "queued320", "free128"]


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


SLIP = parse_release("Nine Inch Nails - The Slip")


@pytest.mark.parametrize(
    ("folder", "matches"),
    [
        ("@@x\\Nine Inch Nails\\07 Ghosts I–IV and The Slip Era (2008)\\2008 - Halo 26 - Ghosts I–IV", False),
        ("@@x\\Nine Inch Nails\\07 Ghosts I–IV and The Slip Era (2008)\\2008 - Halo 27 - The Slip", True),
        ("@@x\\Music\\Nine Inch Nails - The Slip (2008) [FLAC]", True),
        ("@@x\\Music\\Nine Inch Nails - The Slip (2008)\\CD1", True),
        ("@@x\\Music\\Nine Inch Nails - The Slip (2008)\\Disc 2", False),
        ("@@x\\Music\\The Slip\\Artwork", False),
    ],
)
def test_release_title_must_be_in_the_folders_own_name(folder, matches):
    results = [search_result("u", [file_data(f"{folder}\\01 Track.flac")])]

    assert bool(rank_folders(SLIP, results)) is matches


@pytest.mark.parametrize(
    ("line", "folder", "matches"),
    [
        (
            ".g - #4",
            "@@x\\Hip-Hop by Artist\\VA\\VA-Strictly 4 Traps N Trunks Presents - Free C-Murder, Mac & B.G.-2021",
            False,
        ),
        (".g - #4", "@@x\\G:\\_Soundtracks\\Castle\\Сезон 4 (2011-2012)", False),
        (".g - #4", "@@x\\B\\B.G\\B.G. - Ply It How It Go Vol. 4 - 2006", False),
        (".g - #4", "@@x\\Music\\.g\\4 Seasons", False),
        (".g - #4", "@@x\\Grohl Music\\R.O.A.\\G 4 Life", False),
        (".g - The Raw EP", "@@x\\Musik\\g\\g - 1998 - On the Raw Again", False),
        (".g - The Raw EP", "@@x\\Musik\\g\\g - 1997 - The Raw EP", True),
        (".g - #4", "@@x\\The Rebel\\[2020-04-01] I Am Sorry About My Hair Smoke Trak Cigarets G 4 F-ort", False),
        (".g - #4", "@@x\\Music\\[2014] .g - #4", True),
        (".g - #4", "@@x\\Music\\.g - #4 (2014)", True),
        (".g - #4", "@@x\\Music\\.g\\#4", True),
        (".g - #4", "@@x\\Music\\.g\\#4 [2014]\\CD1", True),
        ("Omar-S - 005", "@@x\\House\\Omar S - 005 [FXHE]", True),
        ("Omar-S - 005", "@@x\\Omar-S\\Omar-S Presents 005 Remixes", False),
        ("DJ Stingray - F.T.N.W.O.", "@@x\\Electro\\DJ Stingray - FTNWO [Unknown Precept]", True),
        ("DJ Stingray - F.T.N.W.O.", "@@x\\Electro\\DJ Stingray - F.T.N.W.O. (2008)", True),
        (
            ".g - The Raw EP",
            "@@x\\Sorted By Label)\\[G]\\[Gearbox_Fusion]\\[GBF031][2026][The_Raw_Power_of_Techno_EP]",
            False,
        ),
        (".g - The Raw EP", "@@x\\Music\\.g - The Raw (2014)", True),
        (".g - The Raw EP", "@@x\\Music\\.g\\The Raw EP", True),
        (".g - Chicken Coma", "@@x\\1 a 9\\(.G)\\Chicken Coma_2", True),
        (".g - Chicken Coma", "@@x\\G\\Gearbox\\Chicken Coma", False),
        (
            "DJ Sneak - Sneak Preview EP",
            "@@x\\Music\\DJ SS\\DJ SS - The Sound of The Future Sneak Preview EP FLAC",
            False,
        ),
        ("DJ Sneak - Sneak Preview EP", "@@x\\Music\\DJ Sneak - Sneak Preview EP (1994)", True),
        ("DJ Sneak - Sneak Preview EP", "@@x\\Music\\DJ Sneak\\Sneak Preview EP", True),
        (
            "Age Of Love - The Age Of Love (The Jam & Spoon Mixes)",
            "@@x\\MUSIC\\JAM & SPOON\\[1992] The Age of Love (The Jam & Spoon Mixes)",
            True,
        ),
        (
            "The Cult - The Mail Must Go Through",
            "@@x\\Archival\\Cult - The Mail Must Go Through LP [Orig. 1976] (Mad About Records, 2021)",
            True,
        ),
        ("New Order - Blue Monday", "@@x\\Music\\New Order\\CD 2 - Blue Monday '95", False),
        ("New Order - Blue Monday", "@@x\\music\\New Order\\Blue Monday\u201095 (1995)", False),
        ("New Order - Blue Monday", "@@x\\media\\New Order\\Blue Monday \u201988 (2023 Digital Master)", False),
        ("New Order - Blue Monday", "@@x\\music\\New Order\\Blue Monday (1983)", True),
        ("New Order - Blue Monday '88", "@@x\\media\\New Order\\Blue Monday '88 (2023 Digital Master)", True),
        ("Burial - Kindred EP", "@@x\\Burial - Kindred [Hyperdub 2012]", True),
        ("Burial - Kindred EP", "@@x\\Burial\\Kindred Spirits EP", True),
        ("Burial - Kindred EP", "@@x\\Burial\\EP Collection - Kindred", True),
        ("Burial - Rival Dealer", "@@x\\Burial\\Dealer Rival", False),
        ("Agnès - Jedi House EP", "@@x\\complete\\agnes-jedi_house_ep-(vit015)-web-2013-cbr", True),
        ("Andrés - II", "@@x\\Mac Dre\\Mac Dre & Andre Nickatina - Tales Of II Andres", False),
        ("Andrés - II", "@@x\\ADD NEXT TO ITUNES\\Andrés - II", True),
        ("Andrés - Andrés", "@@x\\ADD NEXT TO ITUNES\\Andrés - II", False),
        ("Andrés - Andrés", "@@x\\Music\\Andrés - Andrés (2003)", True),
        ("Andrés - Andrés", "@@x\\Music\\Andrés\\Andrés", True),
        ("Gesloten Cirkel - Gesloten Cirkel", "@@x\\media\\Gesloten Cirkel", False),
        ("Gesloten Cirkel - Gesloten Cirkel", "@@x\\complete\\Gesloten Cirkel [Submit X] [FLAC] [CodeTempest]", False),
        (
            "Gesloten Cirkel - Gesloten Cirkel",
            "@@x\\Murder Capital\\[M-009] Gesloten Cirkel - Gesloten Cirkel (12'') [2009] V2",
            True,
        ),
        ("Edge Of Motion - Edge Of Motion", "@@x\\Djax\\[DJAX-UP-135] Edge Of Motion - Edge Of Motion - 1992", True),
        (
            "Edge Of Motion - Edge Of Motion",
            "@@x\\Edge Of Motion\\Edge Of Motion-The Nest-(Edge Of Motion)-16BIT-WEB-FLAC-2018-SLSK",
            False,
        ),
        ("Cody Currie - Cody Currie EP", "@@x\\mp3\\Cody Currie - Cody Currie EP", True),
        (
            "Jane's Addiction - Ritual De Lo Habitual",
            "@@x\\Jane’s Addiction\\Jane’s Addiction - Album - 2017 - Alive at Twenty-Five Ritual de lo Habitual",
            False,
        ),
        (
            "Jane's Addiction - Ritual De Lo Habitual",
            "@@x\\Jane's Addiction\\Alive at Twenty-Five - Ritual De Lo Habitual Live",
            False,
        ),
        ("Jane's Addiction - Ritual De Lo Habitual", "@@x\\Jane's Addiction - Ritual De Lo Habitual (1990)", True),
        ("Daft Punk - Alive 2007", "@@x\\Daft Punk - Alive 2007", True),
        ("Jesper Dahlbäck - The Persuader", "@@x\\new_music\\Jesper Dahlbäck aka The Persuader - Skargard", False),
        ("Jesper Dahlbäck - The Persuader", "@@x\\Jesper Dahlbäck - The Persuader (1997)", True),
        ("Letta Mbulu - Letta", "@@x\\dl-0cz\\letta mbulu - letta mbulu sings - 1967", False),
        ("Letta Mbulu - Letta", "@@x\\Letta Mbulu\\Letta Mbulu - Letta (1970)", True),
        ("Letta Mbulu - Letta", "@@x\\Letta Mbulu\\1970 - Letta", True),
        ("Mark Farina - Mushroom Jazz", "@@x\\!!unsorted\\Mark Farina - (2013) Mushroom Jazz Bundle - MP3-V0", False),
        (
            "Mark Farina - Mushroom Jazz",
            "@@x\\Mark Farina\\Mark Farina - Discography\\Mushroom Jazz Discography",
            False,
        ),
        ("Mark Farina - Mushroom Jazz", "@@x\\Mark Farina\\Mark Farina - Mushroom Jazz (1997)", True),
        ("Mark Farina - Mushroom Jazz", "@@x\\Mark Farina\\Mushroom Jazz 7", False),
        ("Mark Farina - Mushroom Jazz", "@@x\\Mark Farina\\2010 - Mushroom Jazz 7 [flac]", False),
        (
            "Mike Huckaby - My Life With The Wave",
            "@@x\\Mike Huckaby\\[SYNTH005] Mike Huckaby - My Life With The Wave 2",
            False,
        ),
        ("Mike Huckaby - My Life With The Wave", "@@x\\Mike Huckaby\\My Life With The Wave (2007)", True),
        ("Kerrier District - Kerrier District", "@@x\\Kerrier District\\Kerrier District 4", False),
        ("Kerrier District - Kerrier District", "@@x\\Kerrier District\\Kerrier District 1", True),
        (".g - Chicken Coma", "@@x\\(.G)\\Chicken Coma_2", True),
        ("Moodymann - Moodymann", "@@x\\Moodymann - Moodymann Collection (2006) [FLAC]", False),
        (
            "Patrice Rushen - Haven't You Heard",
            "@@x\\albums\\Patrice Rushen – Haven't You Heard; The Best Of (Rhino Entertainment Company)",
            False,
        ),
        (
            "Patrice Rushen - Haven't You Heard",
            "@@x\\Patrice Rushen\\Haven’t You Heard - The Best of Patrice Rushen (1996)",
            False,
        ),
        ("Patrice Rushen - Haven't You Heard", "@@x\\Patrice Rushen - Haven't You Heard (1979)", True),
        ("Foo - The Best Of Foo", "@@x\\Foo - The Best Of Foo (2001)", True),
        ("Objekt - Objekt #4", "@@x\\new 4\\Objekt 4 - Facility 77 2004 (320 kbps)", False),
        ("Objekt - Objekt #4", "@@x\\Objekt\\2017 - Objekt #4 (OBJEKT004)", True),
        ("Objekt - Objekt #4", "@@x\\Objekt\\2017 - Objekt #4 (flac)", True),
        ("Objekt - Objekt #4", "@@x\\Objekt\\[2017] objekt #4", True),
        ("Objekt - Objekt #4", "@@x\\Objekt - Objekt #4 [2017] [FLAC]", True),
        ("Alien Rain - Alien Rain IV", "@@x\\Alien Rain\\(2014) Alien Rain IV (AR4)", True),
        ("Nitejams - Nitejams 01", "@@x\\Nitejams\\[2015] Nitejams 01", True),
        ("Alien Rain - Alien Rain IV", "@@x\\Music\\Misc\\Milton Bradley\\[2014] Alien Rain IV", True),
        (
            "Aril Brikha - Art Of Vengeance EP",
            "@@x\\Aril Brikha - Deeparture in Time Revisited (2011) {Art of Vengeance AOVCD001} [FLAC-CD]\\Disc 1",
            False,
        ),
        ("Aril Brikha - Art Of Vengeance EP", "@@x\\Aril Brikha - Art Of Vengeance EP [FRG-17] {1998}", True),
        ("Adam X - Coercive Persuasion EP", "@@x\\Adam X\\Coercive Persuasion EP [SCR Dark Series SCR-D 002]", True),
        (
            "Age Of Love - The Age Of Love (The Jam & Spoon Mixes)",
            "@@x\\Age Of Love - The Age Of Love (The Jam & Spoon Mixes)",
            True,
        ),
        ("X - Night Moves [Remastered]", "@@x\\X - Night Moves [Remastered] [2020]", True),
        ("Brian Eno - Music For Films", "@@x\\Brian Eno\\More Music for Films (2005)", False),
        ("Brian Eno - Music For Films", "@@x\\Brian Eno\\1978 - Music For Films", True),
        ("Brian Eno - More Music For Films", "@@x\\Brian Eno\\More Music for Films (2005)", True),
        (
            "Catz N' Dogz & Gerd Janson - Modern Romance",
            "@@x\\Catz 'n Dogz & Gerd Janson - Modern Romance Remixes (2021.07.23) [320]",
            False,
        ),
        ("Blue Boy - Remember Me", "@@x\\Blue Boy - Remember Me (David Penn Remix)", False),
        ("Blue Boy - Remember Me", "@@x\\the_blue_boy_-_remember_me_(051628-2)_(1997)", True),
        ("Foo - The Remixes", "@@x\\Foo - The Remixes (2001)", True),
        ("Ballet Mechanique - Embody EP", "@@x\\Ballet Mechanique ‎– The Embody EP (Delsin Records ‎– dsr-x20)", True),
        (
            "Frank and Tony - Girl",
            "@@x\\Frank and Tony\\(2014) Frank and Tony - You Go Girl [FLAC - 16 bit - 44.1 kHz]",
            False,
        ),
        (
            "Format - Dance",
            "@@x\\Various Artists\\Club Azuli - Future Sound Of The Dance Underground - 01_06(Unmixed DJ Format)",
            False,
        ),
        ("Butch - Dope", "@@x\\Butch\\Same Like Dope But Different (2022)", False),
        ("Florian Kupfer - Lifetrax", "@@x\\Florian Kupfer - Lifetrax II [2023]", False),
        ("Florian Kupfer - Lifetrax", "@@x\\Florian Kupfer - 2013 - Lifetrax [FLAC]", True),
        ("Function - Ember", "@@x\\Function\\Ember - Dec 2011", True),
        ("Family - Fearless", "@@x\\Family\\Family - 1971 Fearless (2004)", True),
        ("Dubstar - Anxious", "@@x\\2011 - Dubstar, C-Rock, Vermittelnde Elemente - Anxious [PRTR10]", True),
        ("Andrea - Outlines", "@@x\\Andrea\\[IT028] Andrea - Outlines (2015)", True),
        ("Delano Smith - Twilight", "@@x\\SUSHITECH_RECORDS-SUSH30__Delano_Smith-Twilight-SUSH30-Vinyl-2014", True),
        ("Burial + Four Tet - Nova", "@@x\\Burial\\Burial, Four Tet - Nova _ Moth (2022-02-11)", True),
        ("Anton Zap - Pepper Exchange EP", "@@x\\Anton Zap\\Pepper Exchange Vol.2", False),
        ("Anton Zap - Pepper Exchange EP", "@@x\\Anton Zap\\Pepper Exchange EP [2011]", True),
        ("Anthony Child - Maui Jungle Vol 1", "@@x\\Anthony Child\\Maui Jungle Vol. 1", True),
        ("Anthony Child - Maui Jungle Vol 1", "@@x\\Anthony Child\\Maui Jungle Volume 2", False),
        (
            "6th Borough Project - One Night In The Borough Pt/1",
            "@@x\\DOG16_6th_Borough_Project-One_Night_In_The_Borough_Pt_1",
            True,
        ),
    ],
)
def test_matching_against_real_world_folder_names(line, folder, matches):
    results = [search_result("u", [file_data(f"{folder}\\01 Track.flac")])]

    assert bool(rank_folders(parse_release(line), results)) is matches


@pytest.mark.parametrize(
    ("formats", "extension"),
    [((), "flac"), (("mp3",), "mp3"), (("mp3", "flac"), "mp3")],
)
def test_folders_holding_several_formats_keep_only_one(formats, extension):
    names = ["01 Kindred.flac", "01 Kindred.mp3", "02 Loner.flac", "02 Loner.mp3"]

    [candidate] = rank_folders(RELEASE, [kindred("alice", names)], formats=formats)

    assert {file.extension for file in candidate.files} == {extension}
    assert candidate.tracks == 2


@pytest.mark.parametrize(
    ("folder", "names", "expected"),
    [
        (
            "@@x\\Nils Frahm\\2013 - Spaces",
            [("01. An Aborted Beginning.flac", 8), ("Nils Frahm - Spaces - 01 - An Aborted Beginning.flac", 7)],
            ["01. An Aborted Beginning.flac"],
        ),
        (
            "@@x\\Rrose\\Merchant Of Salt",
            [("02 Waterfall 1.aif", 73), ("02 Waterfall.aif", 73)],
            ["02 Waterfall.aif"],
        ),
        (
            "@@x\\Round Two\\New Day",
            [("01 New Day (Club Vocal Mix) 1.mp3", 10), ("01 New Day (Club Vocal Mix).mp3", 17)],
            ["01 New Day (Club Vocal Mix).mp3"],
        ),
        (
            "@@x\\Zombie",
            [("01. Zombie (1).mp3", 28), ("01. Zombie.mp3", 28), ("02. Zombie.mp3", 9)],
            ["01. Zombie.mp3", "02. Zombie.mp3"],
        ),
        (
            "@@x\\Moomin\\time circle",
            [("01 - time circle.2.flac", 76), ("01 - time circle.flac", 76)],
            ["01 - time circle.flac"],
        ),
        (
            "@@x\\Nitejams 01",
            [("01 Untitled.flac", 30), ("02 Untitled.flac", 30)],
            ["01 Untitled.flac", "02 Untitled.flac"],
        ),
        (
            "@@x\\Objekt\\Objekt #4",
            [("01 Needle and Thread.flac", 54), ("Objekt - Objekt #4 - 01 - Needle & Thread.flac", 54)],
            ["01 Needle and Thread.flac"],
        ),
        (
            "@@x\\Midland – Archive 01 - Realtime – GRD001 (2013)",
            [
                ("A Midland - Archive 01 (2).mp3", 13),
                ("A Midland - Archive 01.mp3", 13),
                ("B Midland - Realtime.mp3", 13),
            ],
            ["A Midland - Archive 01.mp3", "B Midland - Realtime.mp3"],
        ),
        (
            "@@x\\Pépé Bradock\\Burning",
            [("A Burning Hot.flac", 40), ("B The Right Way.flac", 40)],
            ["A Burning Hot.flac", "B The Right Way.flac"],
        ),
        (
            "@@x\\Amorf\\Blending light",
            [
                ("E1 - Amorf - Curiosity Step MASTER 2444.flac", 99),
                ("F1 - Amorf - Blending Light MASTER 2444.flac", 96),
            ],
            ["E1 - Amorf - Curiosity Step MASTER 2444.flac", "F1 - Amorf - Blending Light MASTER 2444.flac"],
        ),
        (
            "@@x\\Radio Slave\\[2009] Sex Trax EP",
            [("Ego Trippin - 9A - 126.aif", 68), ("Ego Trippin_PN - 9A - 126.aif", 68)],
            ["Ego Trippin - 9A - 126.aif", "Ego Trippin_PN - 9A - 126.aif"],
        ),
        (
            "@@x\\Shed\\Shot Selection",
            [("selection_one.mp3", 16), ("selection_two.mp3", 16)],
            ["selection_one.mp3", "selection_two.mp3"],
        ),
        (
            "@@x\\Lumen\\With Wit",
            [("Lumen - Holy Ghost-1.mp3", 19), ("Lumen - Holy Ghost.mp3", 19)],
            ["Lumen - Holy Ghost.mp3"],
        ),
        (
            "@@x\\Lumen\\With Wit",
            [("Lumen - Holy Ghost-1-1.mp3", 19), ("Lumen - Holy Ghost.mp3", 19)],
            ["Lumen - Holy Ghost.mp3"],
        ),
        (
            "@@x\\Lumen\\LMN 002",
            [("02 Harbour Lights.mp3", 11), ("1-02 Harbour Lights.mp3", 10)],
            ["02 Harbour Lights.mp3"],
        ),
        (
            "@@x\\Lumen\\LMN 002",
            [("1-02 Harbour Lights.mp3", 11), ("2-02 Harbour Lights.mp3", 10)],
            ["1-02 Harbour Lights.mp3", "2-02 Harbour Lights.mp3"],
        ),
        (
            "@@x\\Lumen\\Rooms",
            [("Lumen - Rooms 1.mp3", 19), ("Lumen - Rooms.mp3", 17)],
            ["Lumen - Rooms 1.mp3", "Lumen - Rooms.mp3"],
        ),
        (
            "@@x\\Lumen\\Vale EP LMN 003",
            [
                ("Lumen - A1 Vale [Rook].mp3", 14),
                ("Lumen - B1 Harbour Lights [R-1.mp3", 15),
                ("Lumen - B1 Harbour Lights [Rook].mp3", 15),
            ],
            ["Lumen - A1 Vale [Rook].mp3", "Lumen - B1 Harbour Lights [R-1.mp3"],
        ),
        (
            "@@x\\Lumen\\Vale EP LMN 003",
            [("Lumen - B1 Harbour Lights.mp3", 15), ("Lumen - B1 Harbour Lights (Dub).mp3", 16)],
            ["Lumen - B1 Harbour Lights.mp3", "Lumen - B1 Harbour Lights (Dub).mp3"],
        ),
        (
            "@@x\\Lumen\\Vale Remixed",
            [("LUMEN - Harbour Lights (Rook Emoti-1.mp3", 12), ("LUMEN - Harbour Lights (Rook Emotion.mp3", 12)],
            ["LUMEN - Harbour Lights (Rook Emotion.mp3"],
        ),
        (
            "@@x\\Lumen\\Vale Remixed",
            [("Lumen - Harbour Lights.mp3", 12), ("Lumen - Harbour Lights Dub.mp3", 13)],
            ["Lumen - Harbour Lights.mp3", "Lumen - Harbour Lights Dub.mp3"],
        ),
    ],
)
def test_duplicate_copies_of_a_track_are_fetched_once(folder, names, expected):
    files = [FolderFile(f"{folder}\\{name}", size * 1024**2) for name, size in names]
    assert [file.name for file in single_format(files)] == expected


@pytest.mark.parametrize(
    ("line", "folder", "names", "expected"),
    [
        (
            "Brian Eno - Music For Films",
            "@@x\\Brian Eno\\Music for Films",
            [
                "Brian Eno - Music For Films - 01 - Aragon.mp3",
                "Brian Eno - Music For Films II - 10 - Under Stars.mp3",
                "Brian Eno - Music For Films III - 01 - Tension Block.mp3",
                "More Music For Films - 02 - Patrolling Wire Borders.mp3",
            ],
            ["Brian Eno - Music For Films - 01 - Aragon.mp3"],
        ),
        (
            "Basic Channel - Quadrant Dub",
            "@@x\\Basic Channel\\Quadrant Dub",
            ["01 Quadrant Dub I.flac", "02 Quadrant Dub II.flac"],
            ["01 Quadrant Dub I.flac", "02 Quadrant Dub II.flac"],
        ),
    ],
)
def test_files_from_a_sequel_sharing_the_folder_are_left_out(line, folder, names, expected):
    results = [search_result("alice", [file_data(f"{folder}\\{name}") for name in names])]
    [found] = rank_folders(parse_release(line), results)
    assert [file.name for file in found.files] == expected


def test_a_folder_holding_only_a_sequel_is_not_offered():
    names = ("Florian Kupfer - Lifetrax II - 01 Postsynaptic.flac", "Florian Kupfer - Lifetrax II - 02 Exo.flac")
    results = [search_result("alice", [file_data(f"@@x\\Florian Kupfer\\Lifetrax\\{name}") for name in names])]
    assert rank_folders(parse_release("Florian Kupfer - Lifetrax"), results) == []


@pytest.mark.parametrize(
    ("line", "folder", "reason"),
    [
        ("Burial - Kindred EP", "@@x\\Burial - Kindred EP", None),
        ("Burial - Kindred EP", "@@x\\Burial\\Untrue", "title not in the folder name"),
        ("Burial - Kindred EP", "@@x\\Other\\Kindred EP", "artist not in the path"),
        ("Kit. - Night Drive EP", "@@x\\Kit\\Night Drive EP", None),
        ("Kit. - Night Drive EP", "@@x\\K\\Kit Morrow\\Kit Morrow - Music For A Night Drive", "artist not in the path"),
        ("Burial - Kindred EP", "@@x\\Burial - Kindred EP Remixes", "remix, live or bundle"),
        ("Florian Kupfer - Lifetrax", "@@x\\Florian Kupfer - Lifetrax II", "sequel"),
        ("Patrice Rushen - Haven't You Heard", "@@x\\Patrice Rushen - Haven't You Heard - The Best Of", "compilation"),
        ("Burial - Pepper Exchange EP", "@@x\\Burial - Pepper Exchange Vol.2", "different volume or part"),
        (".g - #4", "@@x\\.g\\Stuff\\#4 other", "short title not next to the artist"),
        ("Andrés - Andrés", "@@x\\media\\Andrés", "self-titled release not named in full"),
        (
            "Objekt - Objekt #4",
            "@@x\\new 4\\Objekt 4 - Facility 77 2004 (320 kbps)",
            "title starting with the artist's name not on its own",
        ),
        ("Frank and Tony - Girl", "@@x\\Frank and Tony - You Go Girl", "one-word title not opening a part"),
        ("Dinky - Acid In My Fridge", "@@x\\[CORDIG016] Dinky - Acid In My Fridge Parts (2010)", "parts or stems"),
        ("Dinky - Acid In My Fridge", "@@x\\Dinky - Acid In My Fridge (2005)", None),
        ("Foo - Body Parts", "@@x\\Foo - Body Parts", None),
        (
            "The Isley Brothers - It's Your Thing",
            "@@x\\The Isley Brothers\\It’s Your Thing - The Story of The Isley Brothers (1999)",
            "compilation",
        ),
        ("Foo - The Story Of Foo", "@@x\\Foo - The Story Of Foo", None),
        (
            "The Mothers - Freak Out!",
            "@@x\\frank zappa and the mothers of invention - freak out! [60th anniversary] 5cd\\cd5",
            "later disc of a set",
        ),
        ("The Mothers - Freak Out!", "@@x\\The Mothers - Freak Out!\\CD1", None),
    ],
)
def test_explains_why_a_folder_does_not_match(line, folder, reason):
    assert mismatch(parse_release(line), FolderCandidate("alice", folder, (), True, 0, 0)) == reason


def test_rejected_folders_say_why_closest_first():
    results = [
        search_result("far", [file_data("@@far\\Other\\Untrue\\01.flac")]),
        search_result("near", [file_data("@@near\\Burial - Kindred EP Remixes\\01.flac")]),
        search_result("low", [file_data("@@low\\Burial - Kindred EP\\01.mp3", bitrate=128)]),
        search_result("good", [file_data("@@good\\Burial - Kindred EP\\01.flac")]),
    ]

    assert [(found.username, reason) for found, reason in rejected_folders(RELEASE, results, min_bitrate=256)] == [
        ("low", "below the minimum bitrate"),
        ("near", "remix, live or bundle"),
        ("far", "title not in the folder name"),
    ]
    assert len(rejected_folders(RELEASE, results, min_bitrate=256, limit=1)) == 1


def test_empty_files_are_skipped_and_a_folder_of_them_is_not_offered():
    results = [
        search_result("empty", [file_data("@@e\\Burial - Kindred EP\\01 Kindred.mp3", size=0)]),
        search_result(
            "mixed",
            [
                file_data("@@m\\Burial - Kindred EP\\01 Kindred.mp3"),
                file_data("@@m\\Burial - Kindred EP\\02 Loner.mp3", size=0),
            ],
        ),
    ]

    [found] = rank_folders(RELEASE, results)
    assert (found.username, [file.name for file in found.files]) == ("mixed", ["01 Kindred.mp3"])


@pytest.mark.parametrize(
    ("artist", "title", "catno", "folder", "reason"),
    [
        (
            "Unknown Artist",
            "Unknown",
            "YW006",
            "@@x\\Unknown Artist\\Unknown Album",
            "placeholder name without the catalogue number",
        ),
        ("Unknown Artist", "Unknown", "YW006", "@@x\\Yellow Wax\\[YW 006] Unknown Artist - Unknown", None),
        (
            "Unknown Artist",
            "Untitled",
            None,
            "@@x\\Unknown Artist - Untitled",
            "placeholder name without the catalogue number",
        ),
        (
            "Various",
            "2018",
            "glg 2018",
            "@@x\\share\\Various - 2018 - The Ballad of Buster Scruggs",
            "placeholder name without the catalogue number",
        ),
        ("Various", "2018", "glg 2018", "@@x\\Giegling\\[GLG2018] Various - 2018", None),
        ("Unknown Artist", "Persie Edits Volume 1", "PERSIE001", "@@x\\Unknown Artist - Persie Edits Volume 1", None),
        ("Andrés", "Untitled", None, "@@x\\Andrés - Untitled (1999)", None),
    ],
)
def test_placeholder_names_need_the_catalogue_number(artist, title, catno, folder, reason):
    release = ReleaseSpec(f"{artist} - {title}", artist, title, catno=catno)
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("artist", "title", "label", "catno", "folder", "reason"),
    [
        (
            "Various",
            "Forward EP",
            "Mindshake Records",
            "MINDSHAKE012.1",
            "@@x\\Various Artists\\Various Artists -2012- Forward + Rewind • The Future Echo Tapes",
            "title not on its own under a placeholder artist",
        ),
        (
            "Various",
            "Bosconi Stallions",
            "Bosconi Records",
            "BoscoBox001",
            "@@x\\Various Artists\\2013 - Bosconi Stallions - Teona",
            "title not on its own under a placeholder artist",
        ),
        (
            "Various",
            "Fünf",
            "Ostgut Ton",
            "OSTGUTLP07",
            "@@x\\Various Artists-Fünf-(Ostgut Ton)-WEB-FLAC-2010-SLSK",
            None,
        ),
        (
            "Various",
            "Anniversary Sampler 04",
            "Gestalt Records",
            "GST26",
            "@@x\\_Various_Artists_\\Various - 2022 - Anniversary Sampler 04 [Gestalt Records]",
            None,
        ),
        (
            "Unknown Artist",
            "Persie Edits Volume 1",
            "Persies",
            "PERSIE001",
            "@@x\\[PERSIE001] Unknown Artist - Persie Edits Volume 1",
            None,
        ),
        (
            "Various",
            "Detroit Beatdown Vol. 2 EP 3",
            "Third Ear Recordings",
            "3EEP-097",
            "@@x\\Various Artists\\2018 - Detroit Beatdown, Vol. 2 - EP 3",
            None,
        ),
        ("Various", "Inertia #1", "Ann Aimee", "inertia-1", "@@x\\2011\\[INERTIA-1] Various - Inertia #1", None),
    ],
)
def test_titles_under_a_placeholder_artist_must_stand_on_their_own(artist, title, label, catno, folder, reason):
    release = ReleaseSpec(f"{artist} - {title}", artist, title, label=label, catno=catno)
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("artist", "title", "folder"),
    [
        ("Various", "Denham Audio & Friends", "@@x\\Various\\Denham Audio and Friends"),
        ("Denham Audio", "Denham Audio And Friends", "@@x\\Denham Audio\\Denham Audio & Friends"),
        ("Sade", "Couldn't Love You More / Give It Up", "@@x\\Sade\\Couldn't Love You More and Give It Up"),
    ],
)
def test_ampersand_and_and_are_the_same_word(artist, title, folder):
    release = ReleaseSpec(f"{artist} - {title}", artist, title)
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) is None


@pytest.mark.parametrize(
    ("artist", "title", "label", "catno", "folder", "reason"),
    [
        ("Unknown Artist", "Run Disco Run", "Moxie", "MX 008", "@@x\\Moxie\\Run Disco Run", None),
        (
            "Various",
            "Denham Audio & Friends",
            "Cheeky Sneakers",
            "CHEEKY001",
            "@@x\\Cheeky Sneakers\\Denham Audio & Friends",
            None,
        ),
        ("Various", "Fünf", "Ostgut Ton", "OSTGUTLP07", "@@x\\Techno\\[OSTGUTLP07] Fünf", None),
        ("Unknown Artist", "Run Disco Run", "Moxie", "MX 008", "@@x\\House\\Run Disco Run", "artist not in the path"),
        ("Unknown Artist", "Run Disco Run", None, None, "@@x\\Moxie\\Run Disco Run", "artist not in the path"),
    ],
)
def test_label_or_catalogue_number_stands_in_for_a_placeholder_artist(artist, title, label, catno, folder, reason):
    release = ReleaseSpec(f"{artist} - {title}", artist, title, label=label, catno=catno)
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("line", "folder", "reason"),
    [
        (
            "Format - Dance",
            "SLSK MUSIC\\Lossy Format (mp3 usually)\\Instrumental (for the most part)\\Yung Bae\\Dance and Fall in Love",
            "artist not in the path",
        ),
        (
            "Family - Fearless",
            "Music 2\\00 Family Libraries\\0 Jo\\Taylor Swift\\Fearless - Entertainer Redefined",
            "artist not in the path",
        ),
        ("Björk - I Miss You", "B\\Björk\\Singles & EP\\I Miss You\\I Miss You (CD1) (1997) @320", None),
        ("Orbital - Belfast", "Music\\ORBITAL\\Albums\\[1991] Belfast", None),
        ("Moby - Mobility", "1_Storage_WD\\Moby-\\Singles-\\1990 Mobility", None),
        ("Format - Dance", "Music\\Format\\Dance", None),
        ("Format - Dance", "Music\\Format Collection\\Dance", None),
    ],
)
def test_a_one_word_artist_far_up_the_path_must_be_that_folders_whole_name(line, folder, reason):
    assert mismatch(parse_release(line), FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("name", "size", "bitrate", "duration", "expected"),
    [
        ("A1.opus", 8_928_783, None, 450, 159),
        ("A1.mp3", 18_000_000, None, 450, 320),
        ("A1.mp3", 18_000_000, 192, 450, 192),
        ("A1.mp3", 18_000_000, None, None, None),
        ("A1.flac", 60_000_000, None, 450, None),
    ],
)
def test_a_missing_lossy_bitrate_is_worked_out_from_size_and_duration(name, size, bitrate, duration, expected):
    item = file_data(f"@@x\\Artist - Title\\{name}", size, bitrate, duration)
    assert to_folder_file(item).bitrate == expected


@pytest.mark.parametrize(
    ("line", "folder", "reason"),
    [
        (
            "Format - Dance",
            "TECHNO-2020-10\\Mikie_Format-Dance_Device-(WSR042)-SINGLE-WEB-2020-KLIN_INT",
            "artist not in the path",
        ),
        ("Format - #2", "Music\\Format_-_#2-EP-(ESP9120-1)-1992", None),
        ("Truss - Clytha", "Vinyl\\[OCS004] Truss – Clytha (12'', 2012)", None),
        ("Mala - In Luv", "Music\\(2008) Mala - In Luv", None),
        ("Substance - Relish", "complete\\(2008) SV06 Substance - Relish", None),
        ("Davina - Don't You Want It", "Music\\Mad Mike feat. Davina - Don't You Want It", None),
        ("OCB - FM Bass Trax", "Music\\Driss Bennis pres. OCB - FM Bass Trax", None),
        ("Elias - Moneypeople", "PCFX\\PLASTIC_CITY_FX-PCFX020__Elias-Moneypeople-(PCFX020)-WEB-2020-BABAS_INT", None),
        (
            "Bobby. - Space Age EP",
            "complete\\Bobby Christian & His Orchestra - Strings For A Space Age",
            "artist not in the path",
        ),
        ("Bobby. - Space Age EP", "complete\\Bobby - Space Age EP [PCLUB013]", None),
        ("Bobby. - Space Age EP", "complete\\Bobby Space Age EP", None),
        ("Dubstar - Anxious", "shared\\2011 - Dubstar, C-Rock, Vermittelnde Elemente - Anxious [PRTR10]", None),
        ("Samo - Tai Po Kau", "Unsorted\\[l.i.e.s.-blk-03] samo dj - tai po kau", None),
    ],
)
def test_a_one_word_artist_in_the_folder_name_must_open_a_part(line, folder, reason):
    assert mismatch(parse_release(line), FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("folder", "reason"),
    [
        ("share\\Audio sample - mp3\\Drift", "artist not in the path"),
        ("share\\Lossy Sample\\Drift", "artist not in the path"),
        ("share\\Sample\\Drift", None),
        ("share\\Sample Collection\\Drift", None),
        ("share\\2019 - Sample\\Drift", None),
        ("share\\Kit Arlo feat. Sample\\Drift", None),
    ],
)
def test_a_one_word_artist_in_the_parent_folder_must_open_a_part(folder, reason):
    assert mismatch(parse_release("Sample - Drift"), FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("line", "folder", "reason"),
    [
        ("Mark Farina - Mushroom Jazz", "Music\\Mark Farina\\Tribe Sampler Mushroom Jazz (2025)", "compilation"),
        ("Mark Farina - Mushroom Jazz", "Music\\Mark Farina\\Mushroom Jazz (1992)", None),
        (
            "Various - Anniversary Sampler 04",
            "Various\\Various - 2022 - Anniversary Sampler 04 [Gestalt Records]",
            None,
        ),
    ],
)
def test_a_sampler_only_counts_when_the_title_says_so(line, folder, reason):
    assert mismatch(parse_release(line), FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("line", "folder", "reason"),
    [
        (
            "The Isley Brothers - It's Your Thing",
            "music\\loose-tracks\\The Isley Brothers\\It's Your Thing (TMU Throwback Intro) (Clean) 4A 95",
            "DJ edit",
        ),
        ("Artist - Title", "music\\Artist\\Title (Dirty) 128", "DJ edit"),
        ("Artist - Title", "music\\Artist\\Title (Acapella)", "DJ edit"),
        ("The Isley Brothers - It's Your Thing", "music\\The Isley Brothers\\It's Your Thing (1969)", None),
        ("Artist - Intro EP", "music\\Artist\\Intro EP", None),
    ],
)
def test_dj_pool_edits_only_count_when_the_title_says_so(line, folder, reason):
    assert mismatch(parse_release(line), FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("folder", "reason"),
    [
        ("@@x\\Random\\various\\Music\\Catz 'N Dogz feat. Tanika\\Get It Right", "artist not in the path"),
        ("@@x\\Music\\Various Artists\\Get It Right", None),
        ("@@x\\Music\\Various\\Compilations\\Get It Right", "artist not in the path"),
        ("@@x\\Fear Of Flying\\Singles\\Get It Right", None),
        ("@@x\\Various\\2020 - 04\\Get It Right (2011) (flac)", None),
        ("@@x\\Music\\VA - Get It Right [FLAC]", None),
        ("@@x\\Various\\2017 - 08\\VA - Get It Right [FLAC]", None),
    ],
)
def test_a_placeholder_artist_far_up_the_path_is_only_a_sorting_folder(folder, reason):
    release = ReleaseSpec("Various - Get It Right", "Various", "Get It Right", label="Fear Of Flying", catno="FOFVIN1")
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("artist", "title", "catno", "folder", "reason"),
    [
        (
            "Cevin Fisher",
            "Check This Out / The Way We Used To",
            "MX-2036",
            "@@x\\Music\\Cevin Fisher\\The Way We Used To _ Check This Out",
            None,
        ),
        (
            "Motor City Drum Ensemble",
            "Escape To Nowhere / Breath Control",
            "FRR002",
            "@@x\\mp3\\motor city drum ensemble\\[frr 002] motor city drum ensemble - breath control",
            None,
        ),
        (
            "Mark Seven",
            "The Fatal Flaw In Disco / Never Leave",
            "WB 001-12",
            "@@x\\music\\Mark Seven  - The Fatal Flaw in Disco [WB 001-12]",
            None,
        ),
        (
            "Wes Montgomery",
            "California Dreaming / Mr. Walker",
            "VK-10489",
            "@@x\\Music\\Wes Montgomery\\California Dreaming (1966)",
            "title not in the folder name",
        ),
        (
            "Delano Smith",
            "Direct Drive / My Life",
            "MM09",
            "@@x\\Dance Music\\Delano Smith\\Direct Drive",
            "title not in the folder name",
        ),
    ],
)
def test_two_sided_titles_need_both_sides_or_one_side_and_the_catalogue_number(artist, title, catno, folder, reason):
    release = ReleaseSpec(f"{artist} - {title}", artist, title, catno=catno)
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("line", "folder", "reason"),
    [
        (
            "Monophonics / Destruments - Like Yesterday / Freedom",
            "@@x\\FUNK\\KELLY FINNIGAN - MONOPHONICS\\Monophonics - 2011 - Like Yesterday + Freedom [7'']",
            None,
        ),
        (
            "Ben Watt / Justin Martin - Buzzin' Fly Volume 01",
            "@@x\\House\\Justin Martin\\Buzzin' Fly Volume 01",
            None,
        ),
        (
            "Monophonics / Destruments - Like Yesterday / Freedom",
            "@@x\\FUNK\\Monophonics\\Monophonics - 2015 - Sound Of Sinning",
            "title not in the folder name",
        ),
    ],
)
def test_a_split_release_needs_only_one_of_its_artists(line, folder, reason):
    assert mismatch(parse_release(line), FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("line", "folder", "reason"),
    [
        ("iO - Flute / Creeps", "@@x\\music\\iO - 2015 - Flute - Creeps [FLAC]", None),
        ("iO - Flute / Creeps", "@@x\\music\\iO - 2015 - Something Else [FLAC]", "title not in the folder name"),
        (".g - #4", "@@x\\Music\\.g - 2014 - #4", None),
        (".g - #4", "@@x\\Music\\.g - 2014 - #4 Other", "short title not next to the artist"),
        (
            "O/V/R - Post-Traumatic Son (Ben Klock Mixes)",
            "@@x\\Music\\Misc\\OVR\\[2011] Post-Traumatic Son (Ben Klock Mixes)",
            None,
        ),
        (
            "O/V/R - Post-Traumatic Son (Ben Klock Mixes)",
            "@@x\\Music\\Misc\\Various\\[2011] Post-Traumatic Son (Ben Klock Mixes)",
            "artist not in the path",
        ),
    ],
)
def test_a_short_artist_can_be_followed_by_a_year_or_spelt_without_separators(line, folder, reason):
    assert mismatch(parse_release(line), FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("folder", "reason"),
    [
        ("@@x\\new_music\\Ed Davenport - Head Channel [COUNTER005]", None),
        ("@@x\\new_music\\Ed Davenport - Head Channel [COUNTER006]", "title not in the folder name"),
        ("@@x\\new_music\\Someone Else - Head Channel [COUNTER005]", "title not in the folder name"),
    ],
)
def test_a_title_that_is_the_catalogue_number_can_be_a_tag(folder, reason):
    release = ReleaseSpec("Ed Davenport - Counter005", "Ed Davenport", "Counter005", catno="COUNTER005")
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("line", "own_name", "names", "reason"),
    [
        (
            "Cevin Fisher - The Way We Used To",
            "The Way We Used To",
            ["07 The Way We Used To (Acapella Mix).mp3"],
            "only DJ edits",
        ),
        (
            "Cevin Fisher - The Way We Used To",
            "The Way We Used To",
            ["01 The Way We Used To (Original Mix).mp3", "07 The Way We Used To (Acapella Mix).mp3"],
            None,
        ),
        (
            "Cevin Fisher - The Way We Used To (Acapella)",
            "The Way We Used To (Acapella)",
            ["07 The Way We Used To (Acapella Mix).mp3"],
            None,
        ),
    ],
)
def test_a_folder_of_nothing_but_dj_edits_is_not_the_release(line, own_name, names, reason):
    folder = f"@@x\\Music\\Cevin Fisher\\{own_name}"
    files = tuple(FolderFile(f"{folder}\\{name}", 1000) for name in names)
    assert mismatch(parse_release(line), FolderCandidate("alice", folder, files, True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("catno", "folder", "reason"),
    [
        ("fod 32.32", "@@x\\Techno\\2002\\[FOD32.32] Gecko - Just Close Your Eyes (incl. 2002 Rework)", None),
        ("fod 32.32", "@@x\\Techno\\2002\\Gecko - Just Close Your Eyes", "title not in the folder name"),
        ("fod 32.32", "@@x\\Techno\\2002\\[FOD33] Gecko - Just Close Your Eyes", "title not in the folder name"),
    ],
)
def test_a_trailing_bracket_in_the_title_can_go_when_the_catalogue_number_is_there(catno, folder, reason):
    release = ReleaseSpec(
        "Gecko - Just Close Your Eyes (2002 Rework)", "Gecko", "Just Close Your Eyes (2002 Rework)", catno=catno
    )
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("names", "skipped"),
    [
        (["02 Falling In The Right Place.mp3", "03 Good Year, Get High.mp3", "04 Other Way Around.mp3"], True),
        (["04 - Never Leave (original mix).mp3", "05 - Never Leave (pressure dub).mp3"], True),
        (["01 Dawn.flac", "02 Eyes In Clouds.flac", "04 Nightfall.flac"], True),
        (["01 Dawn.flac", "02 Eyes In Clouds.flac", "03 New Day.flac"], False),
        (["1-01 This Music Part 2.flac", "1-02 Real Right.flac", "1-03 This Music Part 1.flac"], False),
        (["01-boris_werner--set_it_off-dh.mp3", "02-boris_werner--in_the_beesmunt-dh.mp3"], False),
        (["a1 - motion.flac", "b1 - stop that groove girl.flac", "b2 - bohicon funk.flac"], False),
        (["A2. Helicopter (Lumen Mix).mp3", "B2. Helicopter (Smooth Landing Mix).mp3"], True),
        (["B1 Night Channel.flac", "B2 Glow.flac"], True),
        (["A1 Dawn.flac", "B1 Glow.flac", "C2 Nightfall.flac"], True),
        (["A1 Dawn.flac", "A2 Glow.flac", "B1 Nightfall.flac", "B2 Under The Pier.flac"], False),
        (["A1 Kit Arlo - Dawn.flac"], True),
        (["a1 - Dawn.flac", "a2 - Glow.flac", "a3 - Nightfall.flac"], True),
        (
            ["LMN7 - A1 - Kit Arlo - Glow.flac", "LMN7 - A2 - Kit Arlo - Dub.flac", "LMN7 - B2 - Kit Arlo - Pier.flac"],
            True,
        ),
        (
            [
                "[LMN 7] Kit Arlo - A1 - Glow.flac",
                "[LMN 7] Kit Arlo - A2 - Dub.flac",
                "[LMN 7] Kit Arlo - B1 - Pier.flac",
            ],
            False,
        ),
        (["Lumen 11 - 02 - Glow.mp3", "Lumen 11 - 03 - Dub.mp3"], True),
        (["Mythos.mp3", "No Mind.mp3", "Secrets.mp3"], False),
        (["02 Loner.flac", "Spirals.mp3"], False),
        (["1.01. Aril Brikha - Groove.mp3", "1.03. Aril Brikha - Wayback.mp3"], False),
        (["01 Wavejumper 1.mp3", "01 Wavejumper.mp3", "02 Countdown Has Begun.mp3"], False),
        (["00-Miki - Friends In Kampala.mp3", "00-Miki - Space Time.mp3"], False),
        (["00 - Backtracking (Schatrax Mix).mp3", "01 - Backtracking.mp3", "02 - Juan Two Five.mp3"], False),
    ],
)
def test_a_numbered_folder_that_skips_tracks_is_missing_some(names, skipped):
    assert skips_tracks(names) is skipped


@pytest.mark.parametrize(
    ("title", "catno", "label", "folder", "matched"),
    [
        ("Inertia #1", "inertia-1", "Ann Aimee", "Music\\T\\The Gandharvas\\A Soap Bubble and Inertia - 1995", False),
        ("Inertia #1", "inertia-1", "Ann Aimee", "Music\\VA\\Inertia #1", True),
        (
            "BD01",
            "BD01",
            "Big Doint",
            "music\\Jamiroquai_(mbid:f4857fb9-e255-4dc6-bd01-e4ca7cc68544)\\Travelling Without Moving_1996_FLAC",
            False,
        ),
        ("BD01", "BD01", "Big Doint", "music\\Big Doint\\[BD01] Various - BD01", True),
        ("Acid Tracks", "TX5003", "Trax Records", "@@x\\HDD\\Phuture - Acid Tracks (Trax Records)", False),
        ("Acid Tracks", "TX5003", "Trax Records", "@@x\\HDD\\Trax Records - Acid Tracks", True),
        ("Necessary Pieces 2", "NT014LP", "Nonplus", "Lossy\\!sorting\\[NT014LP - 2000] Necessary Pieces 2", True),
    ],
)
def test_a_various_release_needs_more_than_a_title_that_happens_to_be_there(title, catno, label, folder, matched):
    release = ReleaseSpec(f"Various - {title}", "Various", title, label=label, catno=catno)
    assert (mismatch(release, FolderCandidate("alice", f"@@x\\{folder}", (), True, 0, 0)) is None) is matched


@pytest.mark.parametrize(
    ("title", "year", "names", "reason"),
    [
        (
            "Blue Monday",
            1983,
            [
                "01. Blue Monday 1988 [12 Version].mp3",
                "02. Beach Buggy [12 Version].mp3",
                "04. Blue Monday [Hardfloor Remix].mp3",
            ],
            "another year's version",
        ),
        ("Blue Monday", 1983, ["01 Blue Monday '88.mp3", "02 Beach Buggy.mp3"], "another year's version"),
        ("Blue Monday", 1983, ["01 Blue Monday.mp3", "02 The Beach.mp3"], None),
        ("Blue Monday 1988", 1988, ["01 Blue Monday 1988.mp3", "02 Beach Buggy.mp3"], None),
        ("Blue Monday", 1983, ["New Order 'Blue Monday' 01. Blue Monday.mp3"], None),
        ("Blue Monday", 1983, ["08 - New Order - Blue Monday (2015 Remaster).flac"], None),
        ("Blue Monday", 1983, ["01 - Beach Buggy - Blue Monday - 2022 (1983).m4a"], None),
    ],
)
def test_a_folder_whose_tracks_name_another_years_version_is_not_the_release(title, year, names, reason):
    folder = f"@@x\\LQ MP3\\New Order\\Singles and EPs\\1995 - {title}"
    release = ReleaseSpec(f"New Order - {title}", "New Order", title, year, "Factory", "FAC 73")
    files = tuple(FolderFile(f"{folder}\\{name}", 1000) for name in names)
    assert mismatch(release, FolderCandidate("alice", folder, files, True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("line", "label", "catno", "folder", "matches"),
    [
        (
            "Various - BD01",
            "Big Doint",
            "BD01",
            "@@x\\Balkan Vinyl\\[Balkan Recordings]\\[BD01] Global Goon - Destroy The Mirror (2014)",
            False,
        ),
        ("Various - BD01", "Big Doint", "BD01", "@@x\\Music\\Various\\[BD01] Various - BD01 (2013)", True),
        (
            "Various - MCDE 1206/07",
            "MCDE",
            "MCDE 1206/07",
            "@@x\\house\\labels\\MCDE\\[MCDE 1206-07] Motor City Drum Ensemble - MCDE 1206-07 (2011)",
            True,
        ),
        (
            "Various - uu006",
            "unknown - untitled",
            "uu006",
            "@@x\\12\\Electronic\\MP3\\VA-Unknown_Untitled_Various_Artists_EP-(UU006)-WEB-2023-BABAS",
            True,
        ),
    ],
)
def test_a_catalogue_number_title_under_a_placeholder_artist_cannot_be_another_artists_record(
    line, label, catno, folder, matches
):
    artist, title = line.split(" - ", 1)
    release = ReleaseSpec(line, artist, title, None, label, catno)
    assert (mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) is None) == matches


@pytest.mark.parametrize(
    ("year", "folder", "reason"),
    [
        (1983, "@@x\\music\\N\\New Order - 1995 - Blue Monday 95 [16-44.1-FLAC-852]", "another year's version"),
        (1983, "@@x\\music\\N\\New Order - 1983 - Blue Monday [16-44.1-FLAC-852]", None),
        (1995, "@@x\\music\\N\\New Order - 1995 - Blue Monday 95 [16-44.1-FLAC-852]", None),
        (None, "@@x\\music\\N\\New Order - 1995 - Blue Monday 95 [16-44.1-FLAC-852]", None),
    ],
)
def test_two_digits_after_the_title_matching_another_year_in_the_name_mark_that_years_version(year, folder, reason):
    release = ReleaseSpec("New Order - Blue Monday", "New Order", "Blue Monday", year, "Factory", "FAC 73")
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("artist", "folder", "reason"),
    [
        ("Various", "@@x\\Music\\Charles Wuorinen\\Various Artists - Genesis (2004) FLAC", "dated before the release"),
        ("Various", "@@x\\Music\\Various Artists\\Genesis (2022)", None),
        ("Various", "@@x\\Music\\VA\\2024 - Genesis", None),
        ("Various", "@@x\\Music\\Various Artists\\Genesis", None),
        ("Seefeel", "@@x\\Music\\Seefeel\\Genesis (2004)", None),
    ],
)
def test_a_placeholder_artists_folder_dated_before_the_release_is_another_record(artist, folder, reason):
    release = ReleaseSpec(f"{artist} - Genesis", artist, "Genesis", 2022, "Superluminal", "SUPLU010")
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("line", "folder", "reason"),
    [
        ("Aquasky vs. Masterblaster - Loko", "@@x\\Passenger\\[PASA088] Aquasky & Masterblaster - Loko (2002)", None),
        ("Mike Dunn Presents Mr. 69 - Phreaky MF", "@@x\\EPs\\Mike Dunn pres. Mr. 69 - Phreaky MF (2008) FLAC", None),
        ("Tevo Howard Ft Rick Howard - House Room EP", "@@x\\music itunes\\Tevo Howard\\House Room EP", None),
        (
            "Da Posse Featuring Christa Jordan - In The Heat Of The Night",
            "@@x\\Da Posse\\In The Heat Of The Night",
            None,
        ),
        (
            "Tommy Vicari Jnr Presents 76 79 - 57 Hertz",
            "@@x\\MP3\\Tommy_Vicari_Jnr-57_Hertz-(CAB43)-WEB-2016-BB",
            None,
        ),
        (
            "Grant Dell, Gareth Oxby, Tribalation - Don't Make Me Wait",
            "@@x\\big chief\\grant dell & gareth oxby - don't make me wait + i don't care",
            None,
        ),
        (
            "Johnny Hunter & Remi Mazet - Passing Through Fyah Ep",
            "@@x\\(( 2024 ))\\johnny hunter - passing through fyah",
            None,
        ),
        (
            "Peven Everett & Stacy Kidd - Groove Thang",
            "@@x\\2011\\Soul_Element_Feat_Peven_Everett_and_Maurice_Joshua-Groove_Thang-(H4L031)-WEB-2011-BSiDE",
            "artist not in the path",
        ),
        ("Earth, Wind & Fire - September", "@@x\\Music\\Earth\\September", "artist not in the path"),
        ("Coke, Stoned & Baileys - The Barry EP", "@@x\\Music\\Coke - The Barry EP", "artist not in the path"),
    ],
)
def test_the_lead_artist_of_a_credit_is_enough(line, folder, reason):
    assert mismatch(parse_release(line), FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("folder", "reason"),
    [
        ("@@x\\Network Records\\NWKT 32 - True Faith - Take Me Away Revisited", "remix, live or bundle"),
        ("@@x\\Network Records\\024 - 1991 - True Faith - Take Me Away [UK 12'' Single] [NWKT 20]", None),
    ],
)
def test_a_revisited_release_is_a_remix_release(folder, reason):
    release = parse_release("True Faith Featuring Bridget Grace With Final Cut - Take Me Away")
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("line", "catno", "folder", "reason"),
    [
        ("Various - Buone Vacanze Vol. 4", "BAP205", "@@x\\MP3\\VA-Buone_Vacanze_Vol._4-(BAP205)-WEB-2024-PTC", None),
        (
            "Various - MINDHELMET 12",
            "HELMET_12",
            "@@x\\FLAC\\VA-Mindhelmet_12-(HELMET12)-24BIT-WEB-FLAC-2023-BABAS",
            None,
        ),
        ("Various - Silias & Friends", "SLS002", "@@x\\MP3\\VA-Silias_and_Friends_001-(SLS002)-WEB-2023-BABAS", None),
        (
            "Various - Genesis",
            "SUPLU010",
            "@@x\\MP3\\VA-Genesis_Of_Trance-WEB-2023-BABAS",
            "title not on its own under a placeholder artist",
        ),
    ],
)
def test_a_scene_groups_tag_after_the_year_is_not_part_of_the_name(line, catno, folder, reason):
    artist, title = line.split(" - ", 1)
    release = ReleaseSpec(line, artist, title, None, None, catno)
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("folder", "reason"),
    [
        ("@@x\\!Nug-Net\\[NUG-NET-01] Various - Nug-Net Class of 2021 Part 1 [2022]", None),
        (
            "@@x\\!Nug-Net\\[NUG-NET-01] Various - Nug-Net Class of 2021 Part 1 Rewound [2022]",
            "title not on its own under a placeholder artist",
        ),
        (
            "@@x\\!Nug-Net\\Someone - Nug-Net Class of 2021 Part 1 [2022]",
            "title not on its own under a placeholder artist",
        ),
    ],
)
def test_a_placeholder_title_can_follow_its_catalogue_number(folder, reason):
    release = ReleaseSpec(
        "Various - Nug-Net Class of 2021 Part 1",
        "Various",
        "Nug-Net Class of 2021 Part 1",
        2022,
        "Nug-Net",
        "NUG-NET-01",
    )
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


def test_a_year_in_the_title_is_not_the_folders_date():
    release = ReleaseSpec(
        "Various - Nug-Net Class of 2021 Part 1",
        "Various",
        "Nug-Net Class of 2021 Part 1",
        2022,
        "Nug-Net",
        "NUG-NET-01",
    )
    folder = "@@x\\!Nug-Net\\[NUG-NET-01] Various - Nug-Net Class of 2021 Part 1"
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) is None


@pytest.mark.parametrize(
    ("folder", "reason"),
    [
        ("@@x\\Furthur Electronix\\[FE076] Tunik - 777 (2022)", None),
        ("@@x\\Furthur Electronix\\[FE076] Someone - Tunik 777 Dub", "short title not next to the artist"),
    ],
)
def test_a_catalogue_number_can_come_before_the_artist_of_a_short_title(folder, reason):
    assert mismatch(parse_release("Tunik - 777"), FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("folder", "reason"),
    [
        ("@@x\\1994\\Techno\\Trybet-Belong-(DR_003)-VINYL-FLAC-1994-EMP", None),
        ("@@x\\June 2023\\Trybet--Belong-DR003-WEB-1994-BABAS", None),
        ("@@x\\Trybet\\2025 - Deep Sea Villain EP", "self-titled release not named in full"),
        ("@@x\\Techno\\Someone Else - Trybet Dub - DR003", "self-titled release not named in full"),
    ],
)
def test_a_self_titled_release_can_be_named_by_artist_and_catalogue_number(folder, reason):
    release = ReleaseSpec("Trybet - Trybet", "Trybet", "Trybet", 1994, "Dance Raw", "DR003")
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("line", "catno", "folder", "reason"),
    [
        (
            "Odd Ray & Kit Arlo - The Long Night Of Saint Jim",
            "LMN 009",
            "@@x\\release\\oddray_and_arlo-the_long_night_of_saint_jim-(lmn009)",
            None,
        ),
        (
            "Various - Harbour Lights Dusk",
            "HBR025",
            "@@x\\labels\\[HBR 025] Various - Harbour Lights - Dusk 320 2013",
            None,
        ),
        (
            "Various - Night Swim Vol.6",
            "LUMEN LTD9",
            "@@x\\Vinyls\\VA - Night Swim Vol.6 (Vinyl Only) LUMEN LTD9",
            None,
        ),
        ("Kit Arlo, Odd Ray - K&O EP", "LMN16", "@@x\\House\\Odd_Ray_x_Kit_Arlo-K_And_O_EP-(LMN16)-WEB-2026-BB", None),
        (
            "Odd Ray & Kit Arlo - The Long Night",
            "LMN 009",
            "@@x\\Odd_Ray-LMN009-(LMN009)-WEB-2023",
            "title not in the folder name",
        ),
        (
            "Odd Ray & Kit Arlo - The Long Night",
            "LMN 009",
            "@@x\\[LMN 009] Odd Ray - The Long Night (Remixes)",
            "remix, live or bundle",
        ),
        (
            "Various - Night Swim Vol.6",
            "LUMEN LTD9",
            "@@x\\VA - Night Swim Vol.7 LUMEN LTD9",
            "different volume or part",
        ),
        (
            "Odd Ray & Kit Arlo - The Long Night",
            "LMN 009",
            "@@x\\oddray_and_arlo-the_long_night",
            "artist not in the path",
        ),
    ],
)
def test_the_catalogue_number_and_full_title_are_enough_without_the_artist(line, catno, folder, reason):
    release = parse_release(line)
    release = ReleaseSpec(line, release.artist, release.title, catno=catno)
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ((("01.mp3", 30_000_000), ("02.mp3", 1162)), 1),
        ((("01.mp3", 30_000_000), ("cover.jpg", 1162)), 0),
        ((("00. (HTOA).flac", 22977), ("01.flac", 40_000_000)), 0),
        ((("01.mp3", 90_000), ("02.mp3", 80_000)), 0),
    ],
)
def test_stubs_count_audio_files_too_small_to_hold_a_track(files, expected):
    assert stubs(list(files)) == expected


@pytest.mark.parametrize(
    "folder",
    [
        "@@x\\samples\\90s\\groovebox\\ambient dub loops\\synth44\\c-lmn01",
        "@@x\\Sample Packs\\Lumen Records\\LMN01",
        "@@x\\Production\\Drum Loops\\LMN01",
    ],
)
def test_a_folder_in_a_sample_library_is_not_a_release(folder):
    release = ReleaseSpec("Various - LMN01", "Various", "LMN01", catno="LMN01")

    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == "in a sample library"


@pytest.mark.parametrize(
    ("folder", "expected"),
    [
        ("@@x\\soulseek\\downloading\\Kit Arlo - Night Channel", "in someone's unfinished downloads"),
        ("Papa\\Museek-incoming\\downloading\\Kit Arlo - Night Channel [FLAC]", "in someone's unfinished downloads"),
        ("@@x\\Labels\\Incomplete\\Lumen Records\\Kit Arlo - Night Channel", None),
        ("@@x\\Music\\Kit Arlo - Downloading\\Kit Arlo - Night Channel", None),
    ],
)
def test_a_folder_of_someone_elses_unfinished_downloads_is_not_a_release(folder, expected):
    release = parse_release("Kit Arlo - Night Channel")

    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == expected


@pytest.mark.parametrize(
    "folder",
    [
        "@@x\\-=VIDEO EDITS=-\\kit arlo\\low tide",
        "@@x\\Video Projects\\Kit Arlo - Low Tide",
    ],
)
def test_a_folder_of_video_editing_sounds_is_not_a_release(folder):
    release = ReleaseSpec("Kit Arlo - Low Tide", "Kit Arlo", "Low Tide")

    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == "in a video editor's files"


def test_a_folder_of_video_game_music_is_still_a_release():
    release = ReleaseSpec("Kit Arlo - Low Tide", "Kit Arlo", "Low Tide")

    assert (
        mismatch(release, FolderCandidate("alice", "@@x\\Video Game Music\\Kit Arlo - Low Tide", (), True, 0, 0))
        is None
    )


@pytest.mark.parametrize(
    ("folder", "names", "expected"),
    [
        ("@@x\\Lumen & Kit Arlo - Evolution & Low Tide (2000)", ["01 - Kit Arlo - Low Tide (Remix).flac"], True),
        ("@@x\\Rook and Vale ft. Kit Arlo - 2010 - Low Tide", ["01 - Low Tide.mp3", "02 - Low Tide (Dub).mp3"], True),
        ("@@x\\Kit Arlo - Low Tide (1980)", ["01 - Low Tide (Lumen Remix).flac"], False),
        ("@@x\\Kit Arlo - Low Tide (2001)", ["01 - Low Tide.flac", "02 - Low Tide (Lumen Remix).flac"], False),
        ("@@x\\Kit Arlo - Low Tide", ["01 - Low Tide (Lumen Remix).flac"], False),
        ("@@x\\Rook ft. Kit Arlo - Low Tide [1979]", ["01 - Low Tide.mp3"], False),
    ],
)
def test_a_later_record_that_remixes_or_features_the_artist_is_not_the_release(folder, names, expected):
    release = ReleaseSpec("Kit Arlo - Low Tide", "Kit Arlo", "Low Tide", 1979)
    files = tuple(FolderFile(f"{folder}\\{name}", 1000) for name in names)

    assert (mismatch(release, FolderCandidate("alice", folder, files, True, 0, 0)) == "a later remix") is expected


@pytest.mark.parametrize(
    ("folder", "tracks", "expected"),
    [
        ("@@x\\Various\\Sounds Like Lumen", 14, "an album, not the EP"),
        ("@@x\\Various\\Sounds Like Lumen EP", 14, None),
        ("@@x\\Various\\Sounds Like Lumen", 4, None),
    ],
)
def test_a_folder_of_many_tracks_without_ep_in_its_name_is_the_album_not_the_ep(folder, tracks, expected):
    release = ReleaseSpec("Various - Sounds Like Lumen EP", "Various", "Sounds Like Lumen EP")
    files = tuple(FolderFile(f"{folder}\\Kit Arlo - Track {n}.flac", 1000) for n in range(1, tracks + 1))

    assert mismatch(release, FolderCandidate("alice", folder, files, True, 0, 0)) == expected


@pytest.mark.parametrize(
    ("year", "folder", "reason"),
    [
        (2019, "@@x\\HOUSE\\[ARTISTS]\\Kit Arlo & Rook\\Kit Arlo- Rook- Vale (2019) [LMN12005] [WEB FLAC]", None),
        (
            2019,
            "@@x\\HOUSE\\[ARTISTS]\\Kit Arlo & Rook\\Kit Arlo- Rook- Vale (2021) [LMN12005] [WEB FLAC]",
            "title not on its own under a placeholder artist",
        ),
        (
            2019,
            "@@x\\HOUSE\\[ARTISTS]\\Kit Arlo & Rook\\Kit Arlo- Rook- Vale [LMN12005] [WEB FLAC]",
            "title not on its own under a placeholder artist",
        ),
        (
            None,
            "@@x\\HOUSE\\[ARTISTS]\\Kit Arlo & Rook\\Kit Arlo- Rook- Vale (2019) [LMN12005] [WEB FLAC]",
            "title not on its own under a placeholder artist",
        ),
    ],
)
def test_a_catalogue_number_title_under_a_placeholder_artist_matches_a_folder_with_that_number_and_year(
    year, folder, reason
):
    release = ReleaseSpec("Various - LMN12005", "Various", "LMN12005", year, "Lumen Recordings", "LMN12005")
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("artist", "catno", "folder", "reason"),
    [
        ("Kit Arlo", "LMN003", "SELLOS\\LUMEN\\LUMEN-LMN003__Kit_Arlo-Lumen_Sunset_Series_3-LMN003-Vinyl-2018", None),
        ("Kit Arlo", "LMN003", "Collection\\2018\\Kit Arlo - Lumen Sunset Series LMN003 (Vinyl Only)", None),
        ("Vale", "LMN 1", "music\\unsorted\\Vale-Lumen_Limited_1-(LMN1)-WEB-2009", None),
        ("Kit Arlo", "LMN003", "music\\K\\Kit Arlo\\Lumen Sunset Series 3", "title not in the folder name"),
        ("Kit Arlo", "LMN003", "music\\Rook-Lumen_Sunset_Series_3-LMN003-Vinyl-2018", "title not in the folder name"),
        ("Kit Arlo", "LMN003", "music\\Kit Arlo\\2018 - Untitled", None),
    ],
)
def test_an_untitled_release_matches_its_artist_and_catalogue_number(artist, catno, folder, reason):
    release = ReleaseSpec(f"{artist} - Untitled", artist, "Untitled", 2018, "Lumen", catno)
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("folder", "reason"),
    [
        ("labels\\Lumen\\[LMN05] VA - Night Sync Volume II (2013) [FLAC]", None),
        ("labels\\Lumen\\[LMN005] VA - Night Sync Volume II (2013) [FLAC]", None),
        ("labels\\Lumen\\[LMN06] VA - Night Sync Volume II (2013) [FLAC]", "artist not in the path"),
    ],
)
def test_any_of_several_catalogue_numbers_counts(folder, reason):
    release = ReleaseSpec(
        "Kit Arlo & Rook - Night Sync Volume II",
        "Kit Arlo & Rook",
        "Night Sync Volume II",
        2013,
        "Lumen",
        "LMN05, LMN005",
    )
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason


@pytest.mark.parametrize(
    ("folder", "reason"),
    [
        (
            "labelpack\\lumen\\[LUMEN047] Kit Arlo - Glow Line # Deep Water (2010)",
            "another of the label's catalogue numbers",
        ),
        (
            "labelpack\\lumen\\Kit_Arlo-Glow_Line_Deep_Water-(LUMEN_047)-WEB-2010",
            "another of the label's catalogue numbers",
        ),
        ("labelpack\\lumen\\[LUMEN050] Kit Arlo - Glow Line # Deep Water (2010)", None),
        ("labelpack\\lumen\\[LUMEN 50] Kit Arlo - Glow Line # Deep Water (2010)", None),
        ("music\\Kit Arlo - Glow Line # Deep Water (Lumen 2010)", None),
        ("music\\Kit Arlo - Glow Line # Deep Water", None),
        ("LUMEN047-LUMEN050\\Kit Arlo - Glow Line # Deep Water", None),
    ],
)
def test_a_folder_naming_another_of_the_labels_catalogue_numbers_is_another_record(folder, reason):
    release = ReleaseSpec(
        "Kit Arlo - Glow Line / Deep Water", "Kit Arlo", "Glow Line / Deep Water", 2010, "Lumen", "LUMEN 050"
    )
    assert mismatch(release, FolderCandidate("alice", folder, (), True, 0, 0)) == reason
