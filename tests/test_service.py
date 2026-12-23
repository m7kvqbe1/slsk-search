import asyncio
from dataclasses import replace
from pathlib import Path

import pytest
from factories import file_data, search_result
from fakes import Clock, FakeGateway

from slsk_search import service as service_module
from slsk_search.config import Config
from slsk_search.folders import FolderCandidate, FolderFile
from slsk_search.network import TransferStatus
from slsk_search.releases import parse_release
from slsk_search.service import Service
from slsk_search.status import build_status
from slsk_search.store import RetryPolicy, Store

QUERY = "Burial Kindred EP"


def folder(username):
    return f"@@{username}\\Burial - Kindred EP"


def kindred(username, names=("01 Kindred.flac", "02 Loner.flac"), **kwargs):
    return search_result(username, [file_data(f"{folder(username)}\\{name}") for name in names], **kwargs)


@pytest.fixture
def config(tmp_path):
    return Config(
        home=tmp_path,
        downloads_dir=tmp_path / "music",
        search_window=0,
        search_interval=0,
        stall_timeout=100,
        start_timeout=50,
        queued_timeout=500,
        retry_backoff=(60,),
        max_attempts=2,
        max_active_releases=2,
    )


@pytest.fixture
def store(tmp_path):
    opened = Store(tmp_path / "state.db")
    yield opened
    opened.close()


def make_service(store, config, gateway, clock=None):
    return Service(store, gateway, config, clock=clock or Clock())


def run(coroutine):
    return asyncio.run(coroutine)


def prepared(store, config, gateway, clock=None, lines=("Burial - Kindred EP",)):
    store.add([parse_release(line) for line in lines], now=0)
    service = make_service(store, config, gateway, clock)
    for _ in lines:
        run(service.search_next())
    return service


def test_search_records_ranked_candidates(store, config):
    gateway = FakeGateway(results={QUERY: [kindred("bob", has_free_slots=False), kindred("alice")]})

    prepared(store, config, gateway)

    [release] = store.releases()
    assert gateway.searched == [QUERY]
    assert release.status == "found"
    assert [candidate.username for candidate in store.candidates(release.id)] == ["alice", "bob"]
    assert store.events()[0].message == "Burial - Kindred EP: 2 folders from 2 users"


def test_search_without_results_waits_to_retry(store, config):
    service = prepared(store, config, FakeGateway())

    assert store.releases()[0].status == "pending"
    assert run(service.search_next()) is None


def test_start_downloads_whole_listed_folder_into_release_directory(store, config):
    listing = [
        FolderFile(f"{folder('alice')}\\{name}", 1000)
        for name in ("01 Kindred.flac", "02 Loner.flac", "03 Ashtray Wasp.flac", "cover.jpg")
    ]
    gateway = FakeGateway(results={QUERY: [kindred("alice")]}, listings={("alice", folder("alice")): listing})
    service = prepared(store, config, gateway)

    assert run(service.start_downloads()) == 1

    target = config.downloads_dir / "Burial - Kindred EP"
    assert [(local) for _, _, local in gateway.queued] == [
        str(target / "01 Kindred.flac"),
        str(target / "02 Loner.flac"),
        str(target / "03 Ashtray Wasp.flac"),
    ]


def test_start_downloads_one_format_from_a_mixed_folder(store, config):
    names = ("01 Kindred.flac", "01 Kindred.mp3", "02 Loner.flac", "02 Loner.mp3")
    listing = [FolderFile(f"{folder('alice')}\\{name}", 1000) for name in names]
    gateway = FakeGateway(results={QUERY: [kindred("alice")]}, listings={("alice", folder("alice")): listing})
    service = prepared(store, config, gateway)

    run(service.start_downloads())

    assert [remote.rsplit("\\", 1)[1] for _, remote, _ in gateway.queued] == ["01 Kindred.flac", "02 Loner.flac"]


def test_start_downloads_falls_back_to_search_files_and_limits_one_release_per_user(store, config):
    gateway = FakeGateway(
        results={
            QUERY: [kindred("alice")],
            "Burial Truant": [search_result("alice", [file_data("@@alice\\Burial - Truant\\1.mp3")])],
        }
    )
    service = prepared(store, config, gateway, lines=("Burial - Kindred EP", "Burial - Truant"))

    assert run(service.start_downloads()) == 1
    assert {username for username, _, _ in gateway.queued} == {"alice"}
    assert len(gateway.queued) == 2


def test_completed_release_is_marked_done_and_transfers_released(store, config):
    gateway = FakeGateway(results={QUERY: [kindred("alice")]})
    service = prepared(store, config, gateway)
    run(service.start_downloads())

    gateway.set_all("alice", "complete")
    run(service.monitor())

    assert store.releases()[0].status == "done"
    assert len(gateway.discarded) == 2
    assert store.events()[0].kind == "completed"


@pytest.mark.parametrize(("shared", "rescans"), [(True, 1), (False, 0)])
def test_completed_release_is_shared_when_downloads_are_in_a_shared_folder(store, config, shared, rescans):
    config = replace(config, shared_dirs=(config.downloads_dir,) if shared else ())
    gateway = FakeGateway(results={QUERY: [kindred("alice")]})
    service = prepared(store, config, gateway)
    run(service.start_downloads())

    gateway.set_all("alice", "complete")
    run(service.monitor())

    assert gateway.rescans == rescans
    assert ("Sharing 20 files in 1 folders" in [event.message for event in store.events()]) is shared


def test_failed_source_is_cleaned_up_and_next_source_started(store, config):
    gateway = FakeGateway(results={QUERY: [kindred("alice"), kindred("bob", has_free_slots=False)]})
    service = prepared(store, config, gateway)
    run(service.start_downloads())
    partial = config.downloads_dir / "Burial - Kindred EP" / "01 Kindred.flac"
    partial.parent.mkdir(parents=True)
    partial.write_bytes(b"partial")

    gateway.set_all("alice", "failed", reason="File not shared.")
    run(service.monitor())
    run(service.start_downloads())

    [release] = store.releases()
    assert not partial.exists()
    assert release.status == "downloading"
    assert store.candidate(release.candidate_id).username == "bob"
    assert "alice File not shared., trying next source" in [event.message.split(": ", 1)[1] for event in store.events()]
    assert store.refusals(since=0) == [{"reason": "File not shared.", "count": 1, "users": 1}]


def test_stalled_source_fails_after_timeout_but_progress_resets_the_clock(store, config):
    clock = Clock()
    gateway = FakeGateway(results={QUERY: [kindred("alice")]})
    service = prepared(store, config, gateway, clock)
    run(service.start_downloads())

    clock.now += 90
    gateway.set_all("alice", "downloading", received=2_000_000)
    run(service.monitor())
    clock.now += 90
    run(service.monitor())
    assert store.releases()[0].status == "downloading"

    clock.now += 20
    run(service.monitor())

    [release] = store.releases()
    assert release.status == "pending"
    assert release.last_error == "stalled for 2 min"
    assert store.refusals(since=0) == []


def test_lost_transfers_are_requeued_but_finished_files_are_not(store, config):
    gateway = FakeGateway(results={QUERY: [kindred("alice")]})
    service = prepared(store, config, gateway)
    run(service.start_downloads())
    first, second = sorted(gateway.transfers)
    gateway.transfers[first] = TransferStatus("complete", 1000, None)
    run(service.monitor())

    gateway.transfers.clear()
    gateway.queued.clear()
    run(service.monitor())

    assert [remote for _, remote, _ in gateway.queued] == [second[1]]


class HangingGateway(FakeGateway):
    def __init__(self, hangs, **kwargs):
        super().__init__(**kwargs)
        self.hangs = hangs

    async def hang_if(self, name):
        if name in self.hangs:
            await asyncio.Event().wait()

    async def discard(self, username, remote_path):
        await self.hang_if("discard")
        await super().discard(username, remote_path)

    async def download(self, username, remote_path, local_path):
        await self.hang_if("download")
        await super().download(username, remote_path, local_path)


def within(coroutine):
    return run(asyncio.wait_for(coroutine, 2))


def test_a_discard_that_never_returns_does_not_stop_a_failed_source_moving_on(store, config, monkeypatch):
    monkeypatch.setattr(service_module, "GATEWAY_TIMEOUT", 0.01)
    gateway = HangingGateway(set(), results={QUERY: [kindred("alice"), kindred("bob")]})
    service = prepared(store, config, gateway)
    run(service.start_downloads())
    gateway.set_all("alice", "failed", reason="File not shared.")
    gateway.hangs.add("discard")

    within(service.monitor())

    [release] = store.releases()
    assert release.status == "found"


def test_a_requeue_that_never_returns_does_not_stop_the_monitor(store, config, monkeypatch):
    monkeypatch.setattr(service_module, "GATEWAY_TIMEOUT", 0.01)
    gateway = HangingGateway(set(), results={QUERY: [kindred("alice")]})
    service = prepared(store, config, gateway)
    run(service.start_downloads())
    gateway.set_all("alice", "incomplete", received=0)
    gateway.hangs.add("download")

    within(service.monitor())

    [release] = store.releases()
    assert release.status == "downloading"


def test_run_until_done_downloads_everything_then_stops(store, config, monkeypatch):
    monkeypatch.setattr(service_module, "MONITOR_INTERVAL", 0)
    monkeypatch.setattr(service_module, "IDLE_SEARCH_POLL", 0)
    store.add([parse_release("Burial - Kindred EP"), parse_release("Nobody - Nothing")], now=0)
    gateway = FakeGateway(results={QUERY: [kindred("alice")]}, auto_complete=True)
    clock = Clock()
    service = make_service(store, config, gateway, clock)

    run(asyncio.wait_for(service.run(asyncio.Event(), "me", until_done=True), timeout=5))

    assert {release.line: release.status for release in store.releases()} == {
        "Burial - Kindred EP": "done",
        "Nobody - Nothing": "pending",
    }
    assert store.meta("service")["username"] == "me"
    assert build_status(store, now=clock.now)["service"]["running"] is False


def test_private_messages_are_logged_once(store, config):
    gateway = FakeGateway()
    service = make_service(store, config, gateway)
    gateway.inbox = [("alice", "Please share some files before downloading")]

    run(service.read_messages())
    run(service.read_messages())

    assert [(event.kind, event.message) for event in store.events()] == [
        ("message", "alice: Please share some files before downloading")
    ]


CHALLENGE = 'To prove you are a human downloading these files, please type "lantern" in this chat.'


def test_a_bot_check_is_answered_once_and_the_release_searched_again(store, config):
    gateway = FakeGateway(results={QUERY: [kindred("alice")]})
    service = prepared(store, config, gateway)
    run(service.start_downloads())
    gateway.set_all("alice", "failed", reason="Verification required")
    run(service.monitor())

    gateway.inbox = [("alice", CHALLENGE)]
    run(service.read_messages())
    gateway.inbox = [("alice", CHALLENGE)]
    run(service.read_messages())

    [release] = store.releases()
    assert gateway.sent == [("alice", "lantern")]
    assert (release.status, release.next_attempt_at) == ("pending", 0)
    assert ("answered", "alice: lantern") in [(event.kind, event.message) for event in store.events()]


def test_a_bot_check_from_someone_never_downloaded_from_is_still_answered(store, config):
    gateway = FakeGateway()
    service = make_service(store, config, gateway)

    gateway.inbox = [("bob", CHALLENGE)]
    run(service.read_messages())

    assert gateway.sent == [("bob", "lantern")]


def test_releases_with_nothing_to_search_for_are_skipped_not_searched(store, config):
    gateway = FakeGateway()
    store.add([parse_release("##### - #####")], now=0)
    service = make_service(store, config, gateway)

    run(service.search_next())

    assert gateway.searched == []
    assert store.releases()[0].status == "skipped"
    assert store.events()[0].message == "##### - #####: nothing to search for"


class HangingListingGateway(FakeGateway):
    async def list_folder(self, username, folder):
        await asyncio.Event().wait()


def test_heartbeat_keeps_beating_while_a_listing_never_returns(store, config, monkeypatch):
    monkeypatch.setattr(service_module, "MONITOR_INTERVAL", 0.01)
    monkeypatch.setattr(service_module, "IDLE_SEARCH_POLL", 0.01)
    clock = Clock()
    gateway = HangingListingGateway(results={QUERY: [kindred("alice")]})
    service = prepared(store, config, gateway, clock)

    async def scenario():
        running = asyncio.create_task(service.run(asyncio.Event(), "me"))
        await asyncio.sleep(0.2)
        clock.now += 120
        await asyncio.sleep(0.2)
        running.cancel()
        return store.meta("service")["heartbeat_at"] if not running.done() else None

    assert run(scenario()) == clock.now


def test_a_listing_that_never_returns_does_not_stop_downloads_starting(store, config, monkeypatch, caplog):
    monkeypatch.setattr(service_module, "GATEWAY_TIMEOUT", 0.01)
    gateway = HangingListingGateway(results={QUERY: [kindred("alice")]})
    service = prepared(store, config, gateway)

    started = run(asyncio.wait_for(service.start_downloads(), timeout=2))

    assert started == 1
    assert store.releases()[0].status == "downloading"
    assert "listing @@alice" in caplog.text


def test_restart_only_forgives_the_downtime_when_timing_stalls(store, config):
    clock = Clock()
    gateway = FakeGateway(results={QUERY: [kindred("alice")]})
    service = prepared(store, config, gateway, clock)
    run(service.start_downloads())
    started = store.releases()[0].progress_at
    store.set_meta("service", {"stopped_at": started + 100})
    clock.now = started + 1000
    stop = asyncio.Event()
    stop.set()

    run(make_service(store, config, gateway, clock).run(stop, "me"))

    assert store.releases()[0].progress_at == started + 900


def test_source_that_never_starts_is_dropped_after_the_start_timeout(store, config):
    clock = Clock()
    gateway = FakeGateway(results={QUERY: [kindred("alice"), kindred("bob", has_free_slots=False)]})
    service = prepared(store, config, gateway, clock)
    run(service.start_downloads())

    clock.now += 60
    run(service.monitor())
    run(service.start_downloads())

    [release] = store.releases()
    assert store.candidate(release.candidate_id).username == "bob"
    assert "alice didn't start within 1 min, trying next source" in [
        event.message.split(": ", 1)[1] for event in store.events()
    ]


def test_source_that_has_queued_the_request_gets_the_longer_queued_timeout(store, config):
    clock = Clock()
    gateway = FakeGateway(results={QUERY: [kindred("alice"), kindred("bob", has_free_slots=False)]})
    service = prepared(store, config, gateway, clock)
    run(service.start_downloads())

    gateway.set_all("alice", "queued", received=0, remotely_queued=True)
    clock.now += 200
    run(service.monitor())

    [release] = store.releases()
    assert release.status == "downloading"
    assert store.candidate(release.candidate_id).username == "alice"


def test_source_that_has_queued_the_request_is_dropped_after_the_queued_timeout(store, config):
    clock = Clock()
    gateway = FakeGateway(results={QUERY: [kindred("alice"), kindred("bob", has_free_slots=False)]})
    service = prepared(store, config, gateway, clock)
    run(service.start_downloads())

    gateway.set_all("alice", "queued", received=0, remotely_queued=True)
    clock.now += 600
    run(service.monitor())
    run(service.start_downloads())

    [release] = store.releases()
    assert store.candidate(release.candidate_id).username == "bob"
    assert "alice didn't start within 8 min, trying next source" in [
        event.message.split(": ", 1)[1] for event in store.events()
    ]


def test_a_queued_source_keeps_the_queued_timeout_across_a_restart(store, config):
    clock = Clock()
    gateway = FakeGateway(results={QUERY: [kindred("alice"), kindred("bob", has_free_slots=False)]})
    service = prepared(store, config, gateway, clock)
    run(service.start_downloads())
    gateway.set_all("alice", "queued", received=0, remotely_queued=True)
    run(service.monitor())

    gateway.set_all("alice", "queued", received=0)
    clock.now += 200
    run(make_service(store, config, gateway, clock).monitor())

    [release] = store.releases()
    assert release.status == "downloading"
    assert store.candidate(release.candidate_id).username == "alice"


def test_source_that_starts_after_a_long_queue_gets_the_full_stall_timeout_from_then(store, config):
    clock = Clock()
    gateway = FakeGateway(results={QUERY: [kindred("alice")]})
    service = prepared(store, config, gateway, clock)
    run(service.start_downloads())

    gateway.set_all("alice", "queued", received=0, remotely_queued=True)
    clock.now += 200
    run(service.monitor())
    gateway.set_all("alice", "downloading", received=10)
    run(service.monitor())
    clock.now += 60
    run(service.monitor())

    assert store.releases()[0].status == "downloading"


def test_source_that_has_started_sending_gets_the_full_stall_timeout(store, config):
    clock = Clock()
    gateway = FakeGateway(results={QUERY: [kindred("alice")]})
    service = prepared(store, config, gateway, clock)
    run(service.start_downloads())

    clock.now += 10
    gateway.set_all("alice", "downloading", received=10)
    run(service.monitor())
    clock.now += 60
    run(service.monitor())

    assert store.releases()[0].status == "downloading"


def stored(username, path):
    return FolderCandidate(username, path, (FolderFile(f"{path}\\01 Track.flac", 1000),), True, 0, 1)


def test_stored_candidates_that_no_longer_match_are_skipped(store, config):
    store.add([parse_release("Burial - Kindred EP")], now=0)
    outdated = stored("bob", "@@bob\\Burial\\Kindred EP Remixes")
    store.record_search(1, [outdated, stored("alice", folder("alice"))], RetryPolicy((60,), 3), now=0)
    service = make_service(store, config, FakeGateway(), Clock())

    run(service.start_downloads())

    [release] = store.releases()
    assert store.candidate(release.candidate_id).username == "alice"
    assert [candidate.outcome for candidate in store.candidates(1)] == ["rejected", "active"]


def test_release_searches_again_when_no_stored_candidate_still_matches(store, config):
    store.add([parse_release("Burial - Kindred EP")], now=0)
    store.record_search(1, [stored("bob", "@@bob\\Burial\\Kindred EP Remixes")], RetryPolicy((60,), 3), now=0)
    service = make_service(store, config, FakeGateway(), Clock())

    assert run(service.start_downloads()) == 0

    [release] = store.releases()
    assert release.status == "pending"
    assert release.last_error == "no longer matches"


def test_download_that_no_longer_matches_is_dropped(store, config):
    store.add([parse_release("Burial - Kindred EP")], now=0)
    outdated = stored("bob", "@@bob\\Burial\\Kindred EP Remixes")
    store.record_search(1, [outdated, stored("alice", folder("alice"))], RetryPolicy((60,), 3), now=0)
    store.start_download(
        1, 1, [(f"{outdated.folder}\\01 Track.flac", str(config.downloads_dir / "x.flac"), 1000)], now=0
    )
    gateway = FakeGateway()
    service = make_service(store, config, gateway, Clock())

    run(service.monitor())

    [release] = store.releases()
    assert release.status == "found"
    assert [candidate.outcome for candidate in store.candidates(1)] == ["failed", None]


def test_failed_source_also_skips_that_users_other_copies(store, config):
    store.add([parse_release("Burial - Kindred EP")], now=0)
    copies = [
        stored("bob", folder("bob")),
        stored("bob", "@@bob\\backup\\Burial - Kindred EP"),
        stored("alice", folder("alice")),
    ]
    store.record_search(1, copies, RetryPolicy((60,), 3), now=0)
    clock = Clock()
    service = make_service(store, config, FakeGateway(), clock)
    run(service.start_downloads())

    clock.now += 60
    run(service.monitor())
    run(service.start_downloads())

    [release] = store.releases()
    assert store.candidate(release.candidate_id).username == "alice"
    assert [candidate.outcome for candidate in store.candidates(1)] == ["failed", "failed", "active"]


def test_start_leaves_out_files_from_a_sequel_in_the_same_folder(store, config):
    names = ("01 Kindred.flac", "Burial - Kindred EP II - 01 Rival.flac")
    listing = [FolderFile(f"{folder('alice')}\\{name}", 1000) for name in names]
    gateway = FakeGateway(results={QUERY: [kindred("alice")]}, listings={("alice", folder("alice")): listing})
    service = prepared(store, config, gateway)

    run(service.start_downloads())

    assert [remote.rsplit("\\", 1)[1] for _, remote, _ in gateway.queued] == ["01 Kindred.flac"]


def remixes(username):
    return search_result(username, [file_data(f"@@{username}\\Burial - Kindred EP Remixes\\01.flac")])


def test_search_without_a_usable_folder_records_why_each_was_rejected(store, config):
    prepared(store, config, FakeGateway(results={QUERY: [remixes("bob")]}))

    assert [(row["username"], row["reason"]) for row in store.rejections(1)] == [("bob", "remix, live or bundle")]


def test_search_with_a_usable_folder_records_no_rejections(store, config):
    prepared(store, config, FakeGateway(results={QUERY: [kindred("alice"), remixes("bob")]}))

    assert store.rejections(1) == []


@pytest.mark.parametrize("listing", [None, [FolderFile("@@bob\\Burial - Kindred EP\\01 Kindred.mp3", 0)]])
def test_stored_candidate_with_only_empty_files_is_skipped(store, config, listing):
    store.add([parse_release("Burial - Kindred EP")], now=0)
    empty = FolderCandidate(
        "bob", "@@bob\\Burial - Kindred EP", (FolderFile("@@bob\\Burial - Kindred EP\\01 Kindred.mp3", 0),), True, 0, 1
    )
    store.record_search(1, [empty, stored("alice", folder("alice"))], RetryPolicy((60,), 3), now=0)
    listings = {} if listing is None else {("bob", "@@bob\\Burial - Kindred EP"): listing}
    service = make_service(store, config, FakeGateway(listings=listings), Clock())

    run(service.start_downloads())

    [release] = store.releases()
    assert store.candidate(release.candidate_id).username == "alice"
    assert [(candidate.username, candidate.outcome) for candidate in store.candidates(1)] == [
        ("bob", "rejected"),
        ("alice", "active"),
    ]


ONE_TRACK = ("01 Kindred.flac",)
THREE_TRACKS = ("01 Kindred.flac", "02 Loner.flac", "03 Ashtray Wasp.flac")


def kept_partial(store, config):
    store.add([parse_release("Burial - Kindred EP")], now=0)
    [release] = store.releases()
    store.record_search(
        release.id,
        [
            FolderCandidate(
                "alice", folder("alice"), (FolderFile(f"{folder('alice')}\\01 Kindred.flac", 1000),), True, 0, 0
            )
        ],
        RetryPolicy((60,), 2),
        now=0,
    )
    [candidate] = store.candidates(release.id)
    old = config.downloads_dir / "Burial - Kindred EP" / "01 Kindred.flac"
    store.start_download(release.id, candidate.id, [(candidate.files[0].remote_path, str(old), 1000)], now=0)
    store.complete(release.id, now=10, upgrade_from=1)
    old.parent.mkdir(parents=True)
    old.write_bytes(b"old")
    return release


def deliver(gateway):
    for _, _, local in gateway.queued:
        Path(local).parent.mkdir(parents=True, exist_ok=True)
        Path(local).write_bytes(b"new")


def test_a_copy_with_fewer_tracks_than_most_is_kept_and_searched_for_again(store, config):
    clock = Clock()
    gateway = FakeGateway(results={QUERY: [kindred("alice", ONE_TRACK), kindred("bob", THREE_TRACKS)]})
    service = prepared(store, config, gateway, clock)
    run(service.start_downloads())
    gateway.set_all("bob", "failed", 0, "Banned")
    run(service.monitor())
    run(service.start_downloads())

    gateway.set_all("alice", "complete")
    run(service.monitor())

    release = store.releases()[0]
    assert (release.status, release.upgrade_from, release.next_attempt_at) == ("done", 1, clock.now + 60)


def test_an_upgrade_search_only_takes_a_fuller_copy(store, config):
    release = kept_partial(store, config)
    gateway = FakeGateway(
        results={QUERY: [kindred("alice", ONE_TRACK), kindred("carol", ONE_TRACK), kindred("dave", THREE_TRACKS)]}
    )

    run(make_service(store, config, gateway).search_next())

    waiting = [c.username for c in store.candidates(release.id) if c.outcome is None]
    assert (store.release(release.id).status, waiting) == ("found", ["dave"])
    assert store.events()[0].message == "Burial - Kindred EP: 1 fuller folders from 1 users"


def test_an_upgrade_search_without_a_fuller_copy_stays_done(store, config):
    release = kept_partial(store, config)
    gateway = FakeGateway(results={QUERY: [kindred("carol", ONE_TRACK)]})

    run(make_service(store, config, gateway).search_next())

    assert store.release(release.id).status == "done"
    assert store.events()[0].message == "Burial - Kindred EP: nothing fuller than the 1-track copy"


def test_a_finished_upgrade_replaces_the_kept_copy_and_moves_it_aside(store, config):
    release = kept_partial(store, config)
    gateway = FakeGateway(results={QUERY: [kindred("dave", THREE_TRACKS)]})
    service = make_service(store, config, gateway)
    run(service.search_next())
    run(service.start_downloads())

    staged = config.downloads_dir / ".upgrades" / "Burial - Kindred EP"
    assert {local for _, _, local in gateway.queued} == {str(staged / name) for name in THREE_TRACKS}
    deliver(gateway)
    gateway.set_all("dave", "complete")
    run(service.monitor())

    final = config.downloads_dir / "Burial - Kindred EP"
    retired = config.home / "music-replaced" / "Burial - Kindred EP"
    found = store.release(release.id)
    assert sorted(path.name for path in final.iterdir()) == sorted(THREE_TRACKS)
    assert (final / "01 Kindred.flac").read_bytes() == b"new"
    assert (retired / "01 Kindred.flac").read_bytes() == b"old"
    assert not staged.exists()
    assert (found.status, found.upgrade_from) == ("done", None)
    assert {Path(file.local_path).parent for file in store.files(found.candidate_id)} == {final}
    assert store.events()[0].message == "Burial - Kindred EP: 3 files, replacing the 1-track copy"


def test_a_failed_upgrade_says_it_keeps_the_current_copy(store, config):
    release = kept_partial(store, config)
    gateway = FakeGateway(results={QUERY: [kindred("dave", THREE_TRACKS)]})
    service = make_service(store, config, gateway)
    run(service.search_next())
    run(service.start_downloads())

    gateway.set_all("dave", "failed", reason="Cancelled")
    run(service.monitor())

    assert store.release(release.id).status == "done"
    assert store.events()[0].message == "Burial - Kindred EP: dave Cancelled, keeping the 1-track copy"


def test_each_search_of_a_release_takes_turns_between_its_wordings(store, config):
    store.add([parse_release("Burial / Kode9 - Kindred EP")], now=0)
    gateway = FakeGateway()
    clock = Clock()
    service = make_service(store, config, gateway, clock)

    for _ in range(2):
        run(service.search_next())
        clock.now += 60

    assert gateway.searched == ["Burial Kode9 Kindred EP", "Burial Kindred"]


def test_searches_of_a_given_up_release_still_take_turns_between_its_wordings(store, config):
    store.add([parse_release("Burial / Kode9 - Kindred EP")], now=0)
    gateway = FakeGateway()
    clock = Clock()
    service = make_service(store, replace(config, retry_backoff=(60,), max_attempts=1), gateway, clock)

    for _ in range(3):
        run(service.search_next())
        clock.now += 61

    assert store.releases()[0].status == "given_up"
    assert gateway.searched == ["Burial Kode9 Kindred EP", "Burial Kindred", "Burial Kode9 Kindred EP"]


def test_a_lone_copy_that_skips_track_numbers_is_kept_and_searched_for_again(store, config):
    clock = Clock()
    gateway = FakeGateway(results={QUERY: [kindred("alice", ("02 Loner.flac", "03 Rain.flac"))]})
    service = prepared(store, config, gateway, clock)
    run(service.start_downloads())

    gateway.set_all("alice", "complete")
    run(service.monitor())

    release = store.releases()[0]
    assert (release.status, release.upgrade_from, release.next_attempt_at) == ("done", 2, clock.now + 60)


def test_a_finished_file_the_peer_sends_again_still_counts_as_finished(store, config):
    gateway = FakeGateway(results={QUERY: [kindred("alice")]})
    service = prepared(store, config, gateway)
    run(service.start_downloads())
    first, second = list(gateway.transfers)
    gateway.transfers[first] = TransferStatus("complete", 5_000_000, None)
    run(service.monitor())

    gateway.transfers[first] = TransferStatus("queued", 5_000_000, None)
    gateway.transfers[second] = TransferStatus("complete", 5_000_000, None)
    run(service.monitor())

    assert store.releases()[0].status == "done"


def test_a_file_already_on_disk_at_full_size_counts_as_finished(store, config):
    gateway = FakeGateway(results={QUERY: [kindred("alice", ("01 Kindred.flac",))]})
    service = prepared(store, config, gateway)
    run(service.start_downloads())
    for _, _, local in gateway.queued:
        Path(local).parent.mkdir(parents=True, exist_ok=True)
        Path(local).write_bytes(b"x" * 5_000_000)
    gateway.set_all("alice", "queued", 5_000_000)

    run(service.monitor())

    assert store.releases()[0].status == "done"


def test_a_lone_track_of_a_various_artists_release_is_kept_and_searched_for_again(store, config):
    clock = Clock()
    lone = search_result(
        "alice", [file_data("@@alice\\Various - Get It Right\\Schatrax - Get It Right.mp3", bitrate=320)]
    )
    gateway = FakeGateway(results={"Various Get It Right": [lone]})
    service = prepared(store, config, gateway, clock, lines=("Various - Get It Right",))
    run(service.start_downloads())

    gateway.set_all("alice", "complete")
    run(service.monitor())

    release = store.releases()[0]
    assert (release.status, release.upgrade_from, release.next_attempt_at) == ("done", 1, clock.now + 60)


def test_a_lone_track_named_after_the_title_is_kept_and_searched_for_again(store, config):
    clock = Clock()
    lone = search_result("alice", [file_data("@@alice\\Kit Arlo\\Low Tide\\01 Low Tide.mp3", bitrate=320)])
    gateway = FakeGateway(results={"Kit Arlo Low Tide": [lone]})
    service = prepared(store, config, gateway, clock, lines=("Kit Arlo - Low Tide",))
    run(service.start_downloads())

    gateway.set_all("alice", "complete")
    run(service.monitor())

    release = store.releases()[0]
    assert (release.status, release.upgrade_from, release.next_attempt_at) == ("done", 1, clock.now + 60)


def test_a_source_that_trickles_in_a_few_bytes_at_a_time_counts_as_stalled(store, config):
    clock = Clock()
    gateway = FakeGateway(results={QUERY: [kindred("alice")]})
    service = prepared(store, config, gateway, clock)
    run(service.start_downloads())

    for received in range(1000, 13000, 1000):
        clock.now += 10
        gateway.set_all("alice", "downloading", received=received)
        run(service.monitor())

    [release] = store.releases()
    assert release.status == "pending"
    assert release.last_error == "stalled for 2 min"


def test_when_nothing_is_due_it_searches_the_release_searched_longest_ago(store, config):
    clock = Clock()
    config = replace(config, retry_backoff=(60, 86400), max_attempts=8)
    service = prepared(store, config, FakeGateway(), clock, lines=("Burial - Kindred EP", "Burial - Truant"))
    clock.now += 61
    run(service.search_next())
    run(service.search_next())
    clock.now += 61
    assert store.next_due(clock.now) is None

    assert run(service.search_next()).line == "Burial - Kindred EP"
    assert run(service.search_next()).line == "Burial - Truant"
    assert run(service.search_next()) is None
    assert [release.attempts for release in store.releases()] == [2, 2]


def test_searching_a_given_up_release_again_does_not_announce_it_again(store, config):
    clock = Clock()
    service = prepared(store, config, FakeGateway(), clock)
    for _ in range(config.max_attempts + 2):
        clock.now += config.retry_backoff[-1] + 1
        run(service.search_next())

    assert [event.kind for event in store.events()].count("given_up") == 1


class HangingSearchGateway(FakeGateway):
    async def search(self, query, window):
        await asyncio.Event().wait()


def test_a_search_that_never_returns_is_given_up_on(store, config, monkeypatch, caplog):
    monkeypatch.setattr(service_module, "GATEWAY_TIMEOUT", 0.01)
    store.add([parse_release("Burial - Kindred EP")], now=0)
    service = make_service(store, config, HangingSearchGateway())

    searched = run(asyncio.wait_for(service.search_next(), timeout=2))

    assert searched.line == "Burial - Kindred EP"
    assert store.releases()[0].attempts == 0
    assert "searching for Burial Kindred EP took over" in caplog.text


def test_a_copy_with_a_track_too_small_to_be_audio_is_kept_and_searched_for_again(store, config):
    clock = Clock()
    broken = search_result(
        "alice",
        [
            file_data("@@alice\\Burial - Kindred EP\\01 Kindred.mp3", size=30_000_000, bitrate=320),
            file_data("@@alice\\Burial - Kindred EP\\02 Loner.mp3", size=20_000_000, bitrate=320),
            file_data("@@alice\\Burial - Kindred EP\\03 Ashtray Wasp.mp3", size=1162, bitrate=320),
        ],
    )
    gateway = FakeGateway(results={QUERY: [broken]})
    service = prepared(store, config, gateway, clock)
    run(service.start_downloads())

    gateway.set_all("alice", "complete")
    run(service.monitor())

    release = store.releases()[0]
    assert (release.status, release.upgrade_from, release.next_attempt_at) == ("done", 2, clock.now + 60)
