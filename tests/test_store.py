import sqlite3
from dataclasses import replace

import pytest

from slsk_search.folders import FolderCandidate, FolderFile
from slsk_search.releases import ReleaseSpec, parse_release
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


def test_research_keeps_a_rejected_source_rejected(store):
    release = add_one(store)
    store.record_search(release.id, [candidate("alice"), candidate("bob")], POLICY, now=0)
    _, first = store.next_download([])
    store.reject_candidate(first.id, "wrong record", POLICY, now=1)

    store.record_search(release.id, [candidate("alice"), candidate("bob")], POLICY, now=2)

    assert [(c.username, c.outcome) for c in store.candidates(release.id)] == [("alice", "rejected"), ("bob", None)]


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


def test_add_keeps_release_metadata(store):
    store.add([ReleaseSpec(".g - Chicken Coma", ".g", "Chicken Coma", 2012, "Real Tone Records", "RTR 061")], now=0)

    [release] = store.releases()

    assert (release.year, release.label, release.catno) == (2012, "Real Tone Records", "RTR 061")
    assert release.spec.catno == "RTR 061"


def test_opening_an_older_database_adds_the_newer_columns(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE releases (id INTEGER PRIMARY KEY, line TEXT NOT NULL UNIQUE, artist TEXT NOT NULL, "
            "title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0, "
            "next_attempt_at REAL NOT NULL DEFAULT 0, last_error TEXT, candidate_id INTEGER, progress_at REAL, "
            "created_at REAL NOT NULL, updated_at REAL NOT NULL, completed_at REAL)"
        )
        connection.execute(
            "INSERT INTO releases (line, artist, title, created_at, updated_at) VALUES ('A - B', 'A', 'B', 0, 0)"
        )
    connection.close()

    [release] = Store(path).releases()

    assert (release.line, release.year, release.label, release.catno, release.upgrade_from) == (
        "A - B",
        None,
        None,
        None,
        None,
    )


def test_rejected_folders_are_kept_per_release_and_updated_by_later_searches(store):
    add_one(store)
    store.record_rejections(1, [(candidate("alice"), "sequel")], now=10)
    store.record_rejections(
        1, [(candidate("alice"), "below the minimum bitrate"), (candidate("bob"), "sequel")], now=20
    )

    assert store.rejections(1) == [
        {
            "username": "alice",
            "folder": "@@x\\Burial - Kindred EP",
            "tracks": 2,
            "extension": "flac",
            "bitrate": None,
            "reason": "below the minimum bitrate",
            "seen_at": 20,
        },
        {
            "username": "bob",
            "folder": "@@x\\Burial - Kindred EP",
            "tracks": 2,
            "extension": "flac",
            "bitrate": None,
            "reason": "sequel",
            "seen_at": 20,
        },
    ]


def finished_with(store, release, username, names=("01.flac",), upgrade_from=None, upgrade_at=0):
    store.record_search(release.id, [candidate(username, names=names)], POLICY, now=0)
    _, chosen = store.next_download([])
    start(store, release.id, chosen)
    store.complete(release.id, now=20, upgrade_from=upgrade_from, upgrade_at=upgrade_at)
    return chosen


def test_a_partial_copy_is_searched_again_once_wanted_releases_are_searched(store):
    partial, wanted = add_one(store, "A - One"), add_one(store, "B - Two")
    finished_with(store, partial, "alice", upgrade_from=1, upgrade_at=100)

    assert store.next_due(now=50).id == wanted.id
    store.skip([wanted.id], now=50)
    assert store.next_due(now=50) is None
    assert store.next_due(now=100).id == partial.id
    assert (store.release(partial.id).status, store.release(partial.id).upgrade_from) == ("done", 1)


def test_an_upgrade_search_that_finds_nothing_keeps_the_copy_then_stops_looking(store):
    release = add_one(store)
    kept = finished_with(store, release, "alice", upgrade_from=1)

    statuses = [store.record_search(release.id, [], POLICY, now=1000 + index) for index in range(3)]

    found = store.release(release.id)
    assert statuses == ["done", "done", "done"]
    assert (found.candidate_id, found.upgrade_from, found.completed_at) == (kept.id, None, 20)
    assert store.next_due(now=10_000) is None


def test_a_failed_upgrade_goes_back_to_the_kept_copy(store):
    release = add_one(store)
    kept = finished_with(store, release, "alice", upgrade_from=1)
    store.record_search(release.id, [candidate("bob", names=("01.flac", "02.flac", "03.flac"))], POLICY, now=30)
    _, fuller = store.next_download([])
    start(store, release.id, fuller)

    assert store.fail_download(release.id, "stalled", POLICY, now=40) == "done"

    found = store.release(release.id)
    assert (found.status, found.candidate_id, found.upgrade_from) == ("done", kept.id, 1)
    assert found.next_attempt_at == 100


def test_a_completed_upgrade_retires_the_old_copy(store):
    release = add_one(store)
    finished_with(store, release, "alice", upgrade_from=1)
    store.record_search(release.id, [candidate("bob", names=("01.flac", "02.flac", "03.flac"))], POLICY, now=30)
    _, fuller = store.next_download([])
    start(store, release.id, fuller)

    store.complete(release.id, now=50)

    found = store.release(release.id)
    assert (found.status, found.candidate_id, found.upgrade_from, found.completed_at) == ("done", fuller.id, None, 50)
    assert {c.username: c.outcome for c in store.candidates(release.id)} == {"alice": "replaced", "bob": "done"}


def test_upgrade_flags_done_releases_with_the_tracks_they_hold(store):
    done, waiting = add_one(store, "A - One"), add_one(store, "B - Two")
    finished_with(store, done, "alice")

    assert store.want_upgrades([done.id, waiting.id], now=5) == 1

    found = store.release(done.id)
    assert (found.upgrade_from, found.attempts, found.next_attempt_at) == (1, 0, 5)
    assert store.upgrading() == 1


def test_partials_are_done_releases_with_fewer_tracks_than_most_copies(store):
    partial, whole = add_one(store), add_one(store, "Burial - Truant")
    three = ("01.flac", "02.flac", "03.flac")
    store.record_search(
        partial.id,
        [
            candidate("alice", names=("01.flac",)),
            candidate("bob", names=three),
            candidate("carol", names=three),
        ],
        POLICY,
        now=0,
    )
    _, first = store.next_download([])
    start(store, partial.id, first)
    store.complete(partial.id, now=10)
    finished_with(store, whole, "dave", names=("01.flac", "02.flac"))

    assert store.partials() == [partial.id]


def test_copies_that_no_longer_match_do_not_make_a_release_partial(store):
    release = add_one(store, "Burial - Truant")
    best_of = "@@x\\Burial\\Truant - The Best Of Burial"
    store.record_search(
        release.id,
        [
            candidate("alice", folder="@@x\\Burial - Truant", names=("01 Truant.flac", "02 Truant (Dub).flac")),
            candidate("bob", folder=best_of, names=("01.flac", "02.flac", "03.flac")),
            candidate("carol", folder=best_of, names=("01.flac", "02.flac", "03.flac")),
        ],
        POLICY,
        now=0,
    )
    _, first = store.next_download([])
    start(store, release.id, first)
    store.complete(release.id, now=10)

    assert store.partials() == []


def test_partials_include_a_lone_copy_that_skips_track_numbers(store):
    skipping, whole = add_one(store), add_one(store, "Burial - Truant")
    finished_with(store, skipping, "alice", names=("02 Loner.flac", "03 Rain.flac"))
    finished_with(store, whole, "bob", names=("01 Truant.flac", "02 Rough Sleeper.flac"))

    assert store.partials() == [skipping.id]


def test_partials_include_any_release_that_arrives_as_a_single_file(store):
    various, ep, title, pair = (
        add_one(store, line)
        for line in ("Various - Get It Right", "Kit Arlo - Room 9 E.P.", "Kit Arlo - Obsolate", "Burial - Truant")
    )
    finished_with(store, various, "alice", names=("Get It Right.flac",))
    finished_with(store, ep, "bob", names=("01 Room 9.mp3",))
    finished_with(store, title, "carol", names=("01 Kit Arlo - Obsolate.mp3",))
    finished_with(store, pair, "dave", names=("Truant.flac", "Truant (Dub).flac"))

    assert store.partials() == [various.id, ep.id, title.id]


def test_a_search_that_only_finds_rejected_folders_waits_to_search_again(store):
    release = add_one(store)
    store.record_search(release.id, [candidate("alice")], POLICY, now=0)
    _, wrong = store.next_download([])
    store.reject_candidate(wrong.id, "a DJ's edit", POLICY, now=5)

    assert store.record_search(release.id, [candidate("alice")], POLICY, now=10) == "pending"
    searched = store.release(release.id)
    assert (searched.status, searched.next_attempt_at) == ("pending", 10 + 600)


def test_an_upgrade_search_that_only_finds_the_copy_it_has_keeps_that_copy(store):
    release = add_one(store)
    chosen = finished_with(store, release, "alice", upgrade_from=1, upgrade_at=10)

    assert (
        store.record_search(release.id, [candidate("alice", names=("01.flac", "02.flac", "03.flac"))], POLICY, now=20)
        == "done"
    )
    searched = store.release(release.id)
    assert (searched.status, searched.candidate_id) == ("done", chosen.id)


def test_the_idle_search_picks_the_release_searched_longest_ago(store):
    for line in ("A - One", "B - Two", "C - Three", "D - Four", "E - Five"):
        add_one(store, line)
    one, two, three, four, five = store.releases()
    store.record_search(one.id, [], POLICY, now=100)
    store.record_search(two.id, [], POLICY, now=50)
    store.record_search(three.id, [], POLICY, now=950)
    store.skip([four.id], now=0)
    finished_with(store, five, "alice")

    assert store.next_idle(now=1000, gap=60).id == two.id
    store.record_search(two.id, [], POLICY, now=1000)
    assert store.next_idle(now=1000, gap=60).id == one.id
    store.record_search(one.id, [], POLICY, now=1000)
    assert store.next_idle(now=1000, gap=60) is None


def test_the_idle_search_includes_given_up_releases(store):
    release = add_one(store)
    for now in range(3):
        store.record_search(release.id, [], POLICY, now=now)

    assert store.release(release.id).status == "given_up"
    assert store.next_idle(now=100, gap=60).id == release.id


def finished_with_sizes(store, release, username, sizes):
    folder = f"@@{username}\\{release.line}"
    files = tuple(FolderFile(f"{folder}\\0{n}.mp3", size) for n, size in enumerate(sizes, 1))
    store.record_search(release.id, [replace(candidate(username, folder), files=files)], POLICY, now=0)
    _, chosen = store.next_download([])
    start(store, release.id, chosen)
    store.complete(release.id, now=20, upgrade_from=None, upgrade_at=0)


def test_partials_include_a_copy_with_a_track_too_small_to_be_audio(store):
    broken, whole = add_one(store, "A - One"), add_one(store, "B - Two")
    finished_with_sizes(store, broken, "alice", (30_000_000, 1162))
    finished_with_sizes(store, whole, "bob", (30_000_000, 20_000_000))

    assert store.partials() == [broken.id]


def test_looking_for_a_fuller_copy_does_not_count_a_track_too_small_to_be_audio(store):
    broken = add_one(store)
    finished_with_sizes(store, broken, "alice", (30_000_000, 20_000_000, 1162))

    store.want_upgrades([broken.id], now=50)

    assert store.release(broken.id).upgrade_from == 2


def test_a_partial_copy_is_not_starved_by_wanted_releases_that_keep_coming_due(store):
    partial, wanted, new = add_one(store, "A - One"), add_one(store, "B - Two"), add_one(store, "C - Three")
    finished_with(store, partial, "alice", upgrade_from=1, upgrade_at=50)
    store.record_search(wanted.id, [], POLICY, now=40)

    assert store.next_due(now=200).id == new.id
    store.skip([new.id], now=200)
    assert store.next_due(now=200).id == partial.id


def test_an_extra_search_that_finds_nothing_does_not_use_up_an_attempt(store):
    release = add_one(store)
    store.record_search(release.id, [], POLICY, now=0)
    before = store.release(release.id)

    assert store.record_search(release.id, [], POLICY, now=30, extra=True) == "pending"

    after = store.release(release.id)
    assert (after.attempts, after.next_attempt_at, after.searched_at) == (before.attempts, before.next_attempt_at, 30)


def test_an_extra_search_does_not_give_a_release_up(store):
    release = add_one(store)
    for now in range(POLICY.max_attempts - 1):
        store.record_search(release.id, [], POLICY, now=now)

    store.record_search(release.id, [], POLICY, now=100, extra=True)

    assert store.release(release.id).status == "pending"


def test_an_extra_search_that_finds_a_folder_still_downloads_it(store):
    release = add_one(store)
    store.record_search(release.id, [], POLICY, now=0)

    assert store.record_search(release.id, [candidate("alice")], POLICY, now=30, extra=True) == "found"


def test_a_release_is_never_given_up_without_a_search_limit(store):
    release = add_one(store)
    endless = RetryPolicy(backoff=(60, 600), max_attempts=0)

    statuses = {store.record_search(release.id, [], endless, now=index * 1000) for index in range(20)}

    assert statuses == {"pending"}
    assert store.next_due(now=100_000).id == release.id


def test_an_upgrade_keeps_looking_without_a_search_limit(store):
    release = add_one(store)
    finished_with(store, release, "alice", upgrade_from=1)
    endless = RetryPolicy(backoff=(60, 600), max_attempts=0)

    for index in range(20):
        store.record_search(release.id, [], endless, now=1000 + index * 1000)

    assert store.release(release.id).upgrade_from == 1
    assert store.next_due(now=100_000).id == release.id
