import asyncio
import time

import pytest
from textual.widgets import DataTable, ProgressBar, TabbedContent

from slsk_search.folders import FolderCandidate, FolderFile
from slsk_search.releases import parse_release
from slsk_search.status import iso
from slsk_search.store import RetryPolicy, Store
from slsk_search.tui import Watch, ago, bar, daily_line, service_line, totals_line, until

NOW = 1_800_000_000


@pytest.mark.parametrize(
    ("offset", "expected"),
    [(None, "never"), (-20, "just now"), (-300, "5 min ago"), (-3 * 3600, "3 h ago"), (-3 * 86_400, "12 Jan, 08:00")],
)
def test_ago(offset, expected, monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    assert ago(None if offset is None else iso(NOW + offset), NOW) == expected


@pytest.mark.parametrize(
    ("offset", "expected"), [(None, "—"), (-60, "due now"), (1800, "in 30 min"), (4 * 3600, "in 4 h")]
)
def test_until(offset, expected):
    assert until(None if offset is None else iso(NOW + offset), NOW) == expected


@pytest.mark.parametrize(("percent", "expected"), [(0, "░░░░░░░░░░"), (45, "████░░░░░░"), (100, "██████████")])
def test_bar(percent, expected):
    assert bar(percent) == expected


@pytest.mark.parametrize(
    ("counts", "expected"),
    [([0, 0, 1, 2, 4], "· · ▂ ▄ █  7 in 5 days, 4 today"), ([0, 0], "· ·  0 in 2 days, 0 today")],
)
def test_daily_line(counts, expected):
    assert daily_line([{"day": str(index), "completed": count} for index, count in enumerate(counts)]) == expected


def test_service_and_totals_lines():
    running = {"service": "running", "username": "me", "speed_kb_s": 1536, "heartbeat_at": iso(NOW - 3)}
    stopped = {"service": "stopped", "username": None, "speed_kb_s": 0, "heartbeat_at": None}
    totals = {
        "releases": 10,
        "done": 4,
        "downloading": 2,
        "queued": 1,
        "waiting_retry": 2,
        "given_up": 1,
        "skipped": 0,
        "downloaded_gb": 3.25,
    }

    assert service_line(running, NOW).plain == "● running as me · 1.5 MB/s · heard from just now"
    assert service_line(stopped, NOW).plain == "● stopped · last heard never"
    assert totals_line(totals) == (
        "4/10 done · 2 downloading · 1 queued · 2 waiting to retry · 1 given up · 3.25 GB received"
    )


def seeded(tmp_path):
    store = Store(tmp_path / "state.db")
    store.add([parse_release(line) for line in ("A - One", "B - Two")], now=0)
    candidate = FolderCandidate("alice", "@@a\\A - One", (FolderFile("@@a\\A - One\\1.flac", 4 * 1024**2),), True, 0, 1)
    store.record_search(1, [candidate], RetryPolicy((60,), 3), now=NOW)
    store.start_download(1, store.candidates(1)[0].id, [("@@a\\A - One\\1.flac", "/x/1.flac", 4 * 1024**2)], now=NOW)
    store.update_file(1, 1024**2, "downloading", None)
    store.record_search(2, [], RetryPolicy((600,), 3), now=NOW)
    store.record_refusal("bob", "Banned", now=NOW)
    store.log(None, "service", "started as me", NOW)
    return store


def test_watch_fills_every_panel_and_picks_up_changes(tmp_path):
    store = seeded(tmp_path)

    async def scenario():
        app = Watch(tmp_path / "state.db", clock=lambda: NOW + 60)
        async with app.run_test() as pilot:
            tables = {table.id: table for table in app.query(DataTable)}
            assert {name: table.row_count for name, table in tables.items()} == {
                "active": 1,
                "problems": 1,
                "recent": 0,
                "refusals": 1,
                "events": 1,
            }
            assert "A - One" in str(tables["active"].get_row_at(0)[0])
            assert str(app.query_one(TabbedContent).get_tab("problems-tab").label) == "Needs attention (1)"
            assert app.query_one(ProgressBar).total == 2

            await pilot.press("4")
            assert app.query_one(TabbedContent).active == "events-tab"

            store.complete(1, now=NOW + 30)
            app.refresh_data()
            await pilot.pause()

            assert tables["active"].row_count == 0
            assert tables["recent"].row_count == 1
            assert app.query_one(ProgressBar).progress == 1

    asyncio.run(scenario())
