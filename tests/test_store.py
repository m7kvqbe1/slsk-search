import pytest

from slsk_search.folders import FolderCandidate, FolderFile
from slsk_search.releases import parse_release
from slsk_search.store import RetryPolicy, Store

POLICY = RetryPolicy(backoff=(60, 600), max_attempts=3)


@pytest.fixture
def store(tmp_path):
    opened = Store(tmp_path / "state.db")
    yield opened
    opened.close()


def candidate(username, folder="@@x\\Burial - Kindred EP", names=("01.flac", "02.flac")):
    return FolderCandidate(
        username=username,
        folder=folder,
        files=tuple(FolderFile(f"{folder}\\{name}", 1000) for name in names),
        has_free_slots=True,
        queue_size=0,
        upload_speed=1000,
    )


def add_one(store, line="Burial - Kindred EP"):
    store.add([parse_release(line)], now=0)
    return store.releases()[-1]


def test_add_ignores_duplicates_and_reports_count(store):
    specs = [parse_release("A - One"), parse_release("B - Two")]

    assert store.add(specs, now=0) == 2
    assert store.add(specs, now=0) == 0
    assert [(r.artist, r.title, r.status) for r in store.releases()] == [
        ("A", "One", "pending"),
        ("B", "Two", "pending"),
    ]


def test_search_without_candidates_backs_off_then_gives_up(store):
    release = add_one(store)

    statuses = [store.record_search(release.id, [], POLICY, now=1000) for _ in range(3)]

    assert statuses == ["pending", "pending", "given_up"]
    assert store.release(release.id).last_error == "no matching folders"


def test_backoff_grows_with_attempts(store):
    release = add_one(store)

    store.record_search(release.id, [], POLICY, now=1000)
    first = store.release(release.id).next_attempt_at
    store.record_search(release.id, [], POLICY, now=1000)

    assert (first, store.release(release.id).next_attempt_at) == (1060, 1600)
    assert store.next_due(now=1599) is None
    assert store.next_due(now=1600).id == release.id


def test_next_download_skips_busy_users_and_takes_best_rank(store):
    release = add_one(store)
    store.record_search(release.id, [candidate("alice"), candidate("bob")], POLICY, now=0)

    assert store.next_download([])[1].username == "alice"
    assert store.next_download(["alice"])[1].username == "bob"
    assert store.next_download(["alice", "bob"]) is None


def start(store, release_id, chosen):
    store.start_download(
        release_id, chosen.id, [(file.remote_path, f"/local/{file.name}", file.size) for file in chosen.files], now=5
    )


def test_download_lifecycle_falls_back_to_next_candidate_then_completes(store):
    release = add_one(store)
    store.record_search(release.id, [candidate("alice"), candidate("bob")], POLICY, now=0)

    _, first = store.next_download([])
    start(store, release.id, first)
    [download] = store.downloads()
    assert (download.release.status, download.candidate.username, len(download.files)) == ("downloading", "alice", 2)

    assert store.fail_download(release.id, "stalled", POLICY, now=10) == "found"
    _, second = store.next_download([])
    start(store, release.id, second)
    store.complete(release.id, now=20)

    assert store.release(release.id).status == "done"
    assert [(c.username, c.outcome, c.outcome_reason) for c in store.candidates(release.id)] == [
        ("alice", "failed", "stalled"),
        ("bob", "done", None),
    ]


def test_failing_last_candidate_schedules_a_new_search(store):
    release = add_one(store)
    store.record_search(release.id, [candidate("alice")], POLICY, now=0)
    _, only = store.next_download([])
    start(store, release.id, only)

    assert store.fail_download(release.id, "File not shared.", POLICY, now=100) == "pending"
    assert store.release(release.id).next_attempt_at == 160


def test_research_resets_failed_sources_and_retires_missing_ones(store):
    release = add_one(store)
    store.record_search(release.id, [candidate("alice"), candidate("bob")], POLICY, now=0)
    _, first = store.next_download([])
    start(store, release.id, first)
    store.fail_download(release.id, "stalled", POLICY, now=1)

    store.record_search(release.id, [candidate("alice")], POLICY, now=2)

    assert [(c.username, c.outcome) for c in store.candidates(release.id)] == [("alice", None), ("bob", "stale")]


def test_retry_and_skip_only_touch_eligible_releases(store):
    waiting, busy = add_one(store, "A - One"), add_one(store, "B - Two")
    store.record_search(waiting.id, [], POLICY, now=0)
    store.record_search(busy.id, [candidate("alice")], POLICY, now=0)
    _, chosen = store.next_download([])
    start(store, busy.id, chosen)

    assert store.retry([waiting.id, busy.id], now=1) == 1
    assert store.release(waiting.id).next_attempt_at == 0
    assert store.skip([waiting.id, busy.id], now=1) == 1
    assert store.counts() == {
        "pending": 0,
        "found": 0,
        "downloading": 1,
        "done": 0,
        "given_up": 0,
        "skipped": 1,
    }


def test_events_and_meta_round_trip(store):
    store.log(None, "started", "service started", now=1)
    store.log(None, "searched", "found 2", now=2)
    store.set_meta("heartbeat", {"pid": 1})

    assert [event.kind for event in store.events()] == ["searched", "started"]
    assert store.meta("heartbeat") == {"pid": 1}
    assert store.meta("missing") is None


def test_refusals_are_grouped_by_reason_within_the_window(store):
    store.record_refusal("alice", "Banned", now=10)
    store.record_refusal("bob", "Banned", now=20)
    store.record_refusal("bob", "Banned", now=30)
    store.record_refusal("carol", "Too many files", now=40)
    store.record_refusal("dave", "Banned", now=1)

    assert store.refusals(since=5) == [
        {"reason": "Banned", "count": 3, "users": 2},
        {"reason": "Too many files", "count": 1, "users": 1},
    ]
