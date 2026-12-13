import json

from slsk_search.cli import main
from slsk_search.dashboard import snapshot
from slsk_search.folders import FolderCandidate, FolderFile
from slsk_search.releases import parse_release
from slsk_search.store import RetryPolicy, Store

DAY = 86_400
NOW = 1_800_000_000


def test_snapshot_shapes_every_dataset(tmp_path):
    store = Store(tmp_path / "state.db")
    store.add([parse_release(line) for line in ("A - One", "B - Two", "C - Three")], now=0)
    candidate = FolderCandidate("alice", "@@a\\A - One", (FolderFile("@@a\\A - One\\1.flac", 4 * 1024**2),), True, 0, 1)
    store.record_search(1, [candidate], RetryPolicy((60,), 3), now=NOW)
    store.start_download(1, store.candidates(1)[0].id, [("@@a\\A - One\\1.flac", "/x/1.flac", 4 * 1024**2)], now=NOW)
    store.update_file(1, 1024**2, "downloading", None)
    store.record_search(2, [], RetryPolicy((600,), 3), now=NOW)
    store.record_refusal("bob", "Banned", now=NOW)

    data = snapshot(store, NOW + 120)

    assert data["totals"] == [
        {
            "releases": 3,
            "done": 0,
            "downloading": 1,
            "queued": 1,
            "waiting_retry": 1,
            "given_up": 0,
            "skipped": 0,
            "downloaded_gb": 0.0,
            "speed_kb_s": 0,
            "service": "stopped",
            "username": None,
            "heartbeat_at": None,
        }
    ]
    assert data["active"] == [
        {
            "id": 1,
            "release": "A - One",
            "username": "alice",
            "files": "0/1",
            "percent": 25,
            "size_mb": 4.0,
            "state": "downloading",
            "idle_minutes": 2,
        }
    ]
    assert [problem["release"] for problem in data["problems"]] == ["B - Two"]
    assert data["refusals"] == [{"reason": "Banned", "count": 1, "users": 1}]
    assert len(data["daily"]) == 14
    assert data["daily"][-1]["completed"] == 0


def test_daily_counts_completions_by_utc_day(tmp_path):
    store = Store(tmp_path / "state.db")
    store.add([parse_release("A - One"), parse_release("B - Two")], now=0)
    store.complete(1, now=NOW - DAY)
    store.complete(2, now=NOW)

    daily = snapshot(store, NOW)["daily"]

    assert [row["completed"] for row in daily[-2:]] == [1, 1]
    assert [row["release"] for row in snapshot(store, NOW)["recent"]] == ["B - Two", "A - One"]


def test_dashboard_data_command_writes_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv("SLSK_HOME", str(tmp_path))
    output = tmp_path / "snapshot.json"

    assert main(["dashboard-data", "-o", str(output)]) == 0

    assert set(json.loads(output.read_text())) == {
        "generated_at",
        "totals",
        "active",
        "problems",
        "recent",
        "daily",
        "events",
        "refusals",
    }
