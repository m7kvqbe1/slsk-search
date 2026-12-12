import csv
import json

from factories import file_data, search_result

from slsk_search.matches import to_matches
from slsk_search.report import QueryReport, summary_line, write_csv, write_json


def sample_reports():
    matches = to_matches([search_result("alice", [file_data("@@a\\Song.mp3", size=8_388_608, bitrate=320)])])
    return [QueryReport("Artist - Song", 1, 1, matches), QueryReport("Missing", 0, 0, [])]


def test_write_json_and_csv(tmp_path):
    reports = sample_reports()

    write_json(tmp_path / "out.json", reports)
    write_csv(tmp_path / "out.csv", reports)

    written = json.loads((tmp_path / "out.json").read_text())
    rows = list(csv.DictReader((tmp_path / "out.csv").open()))
    assert [entry["query"] for entry in written] == ["Artist - Song", "Missing"]
    assert written[0]["matches"][0]["username"] == "alice"
    assert [(row["query"], row["rank"], row["filename"]) for row in rows] == [("Artist - Song", "1", "Song.mp3")]


def test_summary_line():
    best, missing = sample_reports()

    assert summary_line(best) == (
        "Artist - Song: 1 files from 1 users, best: Song.mp3 (320 kbps, 8.0 MB) from alice, free slot"
    )
    assert summary_line(missing) == "Missing: 0 files from 0 users, best: no matches"
