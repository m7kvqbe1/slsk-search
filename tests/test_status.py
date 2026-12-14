import json

import pytest

from slsk_search.cli import main
from slsk_search.config import Config
from slsk_search.releases import parse_release
from slsk_search.status import build_status, format_status, human_bytes
from slsk_search.store import RetryPolicy, Store


@pytest.mark.parametrize(
    ("size", "expected"),
    [(0, "0 B"), (1023, "1023 B"), (1536, "1.5 KB"), (5 * 1024**3, "5.0 GB")],
)
def test_human_bytes(size, expected):
    assert human_bytes(size) == expected


def test_build_status_reports_service_totals_and_problems(tmp_path):
    store = Store(tmp_path / "state.db")
    store.add([parse_release("A - One"), parse_release("B - Two")], now=0)
    store.record_search(1, [], RetryPolicy((60,), 1), now=0)
    store.set_meta(
        "service", {"pid": 42, "username": "me", "started_at": 0, "heartbeat_at": 90, "download_speed": 2048}
    )

    status = build_status(store, now=100)

    assert status["service"]["running"] is True
    assert status["totals"]["releases"] == 2
    assert status["totals"]["given_up"] == 1
    assert status["problems"] == [
        {
            "id": 1,
            "release": "A - One",
            "status": "given_up",
            "attempts": 1,
            "next_attempt_at": None,
            "last_error": "no matching folders",
        }
    ]
    assert format_status(status).splitlines()[0] == "Service: running as me (pid 42), 2.0 KB/s"


def test_status_summarises_refusals_from_the_last_week(tmp_path):
    store = Store(tmp_path / "state.db")
    store.record_refusal("alice", "Banned", now=0)
    store.record_refusal("bob", "Banned", now=8 * 86_400)
    store.record_refusal("carol", "Banned", now=8 * 86_400)

    status = build_status(store, now=9 * 86_400)

    assert status["refusals"] == [{"reason": "Banned", "count": 2, "users": 2}]
    assert "Refused in the last 7 days: Banned ×2 (2 users)" in format_status(status).splitlines()


def test_service_counts_as_stopped_when_heartbeat_is_stale(tmp_path):
    store = Store(tmp_path / "state.db")
    store.set_meta("service", {"heartbeat_at": 0, "download_speed": 2048})

    assert build_status(store, now=1000)["service"]["running"] is False


def test_cli_add_list_status_retry_skip(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SLSK_HOME", str(tmp_path))
    wanted = tmp_path / "wanted.txt"
    wanted.write_text("# EPs\nBurial - Kindred EP\nBurial - Truant\nBurial - Kindred EP\n")

    def run_json(*argv):
        assert main([*argv, "--json"]) == 0
        return json.loads(capsys.readouterr().out)

    assert run_json("add", str(wanted)) == {"added": 2, "already_listed": 0, "invalid": []}
    assert [item["release"] for item in run_json("list")] == ["Burial - Kindred EP", "Burial - Truant"]
    assert run_json("skip", "2") == {"skipped": 1}
    assert run_json("retry", "2") == {"retried": 1}
    assert run_json("status")["totals"]["pending"] == 2
    assert run_json("upgrade", "1") == {"upgrading": 0}
    assert run_json("upgrade", "--partials") == {"upgrading": 0}
    assert run_json("status")["totals"]["upgrading"] == 0
    assert Config(home=tmp_path).database_path.exists()


def test_cli_adds_a_json_list_and_reports_invalid_items(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SLSK_HOME", str(tmp_path))
    wanted = tmp_path / "wanted.json"
    item = {"artist": ".g", "title": "Chicken Coma", "year": 2012, "label": "Real Tone Records", "catno": "RTR 061"}
    wanted.write_text(json.dumps([item, {"artist": ".g"}]))

    assert main(["add", str(wanted), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "added": 1,
        "already_listed": 0,
        "invalid": ["item 2: title must be text"],
    }
    assert main(["list", "--json"]) == 0
    [listed] = json.loads(capsys.readouterr().out)
    assert {key: listed[key] for key in ("release", "year", "label", "catno")} == {
        "release": ".g - Chicken Coma",
        "year": 2012,
        "label": "Real Tone Records",
        "catno": "RTR 061",
    }


def test_cli_add_refuses_broken_json(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SLSK_HOME", str(tmp_path))
    wanted = tmp_path / "wanted.json"
    wanted.write_text("[{")

    assert main(["add", str(wanted)]) == 2
    assert "not valid JSON" in capsys.readouterr().err
