import random
import sys
import time
from pathlib import Path

from slsk_search.folders import FolderCandidate, FolderFile
from slsk_search.releases import ReleaseSpec
from slsk_search.store import RetryPolicy, Store

DAY = 86_400
MB = 1024**2
POLICY = RetryPolicy(backoff=(3600, 14_400, 43_200, DAY), max_attempts=8)
GIVE_UP = RetryPolicy(backoff=(DAY,), max_attempts=1)

FINISHED = [
    "Marlowe Quay - Low Tide Sessions",
    "Tessellate - Grid Theory EP",
    "Ferrous Bloom - Oxide",
    "Halden Ross - Night Bus Home",
    "Night Index - Catalogue One",
    "Coral Static - Reef Signals",
    "Owen Pryce - Field Recordings Vol. 1",
    "Unit Seven - Seventh Floor",
    "Amber Lattice - Prism Dub",
    "The Quiet Arcade - Coin Return",
    "Selma Varga - Undertow",
    "Kiln - Fired Up EP",
    "Lowland Drift - Peat",
    "Mirror Orchard - Reflections",
    "Pale Harbour - Fog Horn",
    "Orbit Gardens - Satellite Bloom",
    "Juno Marsh - Wetlands",
    "Cassette Ghost - Side B",
    "Velvet Engine - Idle Hours",
    "Rook & Pawn - Endgame",
    "Basalt - Columns",
    "Isla Fenn - Saltwater",
    "Hollow Pines - Resin",
    "Signal Forest - Canopy",
    "Glass Meridian - Noon",
    "Tidal Archive - Deep Storage",
    "Copper Lane - Patina",
    "Lumen Drift - Afterglow",
    "Paper Satellites - Fold",
    "Dusk Assembly - Gathering",
    "North Relay - Repeater",
    "Slate Choir - Hymns For Machines",
    "Moss Theory - Undergrowth",
    "Harbour Lights - Mooring",
    "Ember Static - Kindling",
    "Violet Hour - Twilight Dubs",
]
DOWNLOADING = [
    ("Kestrel Loop - Hover EP", "deepcuts_92", 4, 0.62),
    ("Atlas Paper - Folded Maps", "basement_tapes", 9, 0.18),
    ("Sundial Club - Shadow Play", "lowtide", 3, 0.87),
    ("Brine - Salt Flats", "vinylcrate", 5, 0.0),
]
WAITING = [
    ("Neon Fathom - Pressure", "no matching folders", 2),
    ("Granite Youth - Quarry", "vinylcrate stalled for 61 min", 3),
    ("Lyric Engine - Verse", "no matching folders", 2),
    ("Polar Ward - Ice Station", "no matching folders", 4),
    ("Thorn & Thistle - Hedgerow", "deepcuts_92 Banned", 2),
]
GIVEN_UP = ["Ghost Signal - Unreleased Demos", "Static Saints - White Label"]
QUEUED = [
    "Marigold Circuit - Bloom Logic",
    "Fen Radio - Marshland Broadcast",
    "Opal Index - Gemstone",
    "Cinder Path - Ash Walk",
    "Quartz Avenue - Clear Cut",
    "River Script - Current",
]
USERS = ["vinylcrate", "deepcuts_92", "basement_tapes", "lowtide", "minimal_mike", "crate_digger", "dubplate_dan"]
REFUSALS = [
    ("Too many files", 3),
    ("Banned", 1),
    ("Overwhelmed with requests; try again later.", 2),
    ("Cancelled", 4),
]


def spec(line: str) -> ReleaseSpec:
    artist, title = line.split(" - ", 1)
    return ReleaseSpec(line, artist, title)


def candidate(line: str, username: str, tracks: int) -> FolderCandidate:
    folder = f"@@{username}\\Music\\{line}"
    files = tuple(
        FolderFile(f"{folder}\\{number:02} Track {number}.flac", random.randint(25, 60) * MB)
        for number in range(1, tracks + 1)
    )
    return FolderCandidate(username, folder, files, True, 0, 0)


def release_id(store: Store, line: str) -> int:
    return next(release.id for release in store.releases() if release.line == line)


def begin(store: Store, line: str, username: str, tracks: int, now: float) -> int:
    rid = release_id(store, line)
    found = candidate(line, username, tracks)
    store.record_search(rid, [found], POLICY, now)
    chosen = store.candidates(rid)[0]
    plan = [(file.remote_path, f"/tmp/demo/{line}/{file.name}", file.size) for file in found.files]
    store.start_download(rid, chosen.id, plan, now)
    store.log(rid, "started", f"{line}: {tracks} files from {username}", now)
    return rid


def seed(store: Store, now: float) -> list[int]:
    store.add(
        [spec(line) for line in FINISHED + [item[0] for item in DOWNLOADING + WAITING] + GIVEN_UP + QUEUED],
        now - 14 * DAY,
    )

    for index, line in enumerate(FINISHED):
        finished_at = now - DAY * (13 * (1 - index / len(FINISHED)) ** 2) - random.randint(600, 7200)
        tracks = random.randint(2, 10)
        rid = begin(store, line, random.choice(USERS), tracks, finished_at - 900)

        for file in store.files(store.release(rid).candidate_id):
            store.update_file(file.id, file.size, "complete", None)

        store.complete(rid, finished_at)
        store.log(rid, "completed", f"{line}: {tracks} files", finished_at)

    for line, reason, attempts in WAITING:
        rid = release_id(store, line)

        for attempt in range(attempts):
            store.record_search(rid, [], POLICY, now - (attempts - attempt) * 3600)

        store.connection.execute("UPDATE releases SET last_error = ? WHERE id = ?", (reason, rid))
        store.connection.commit()

    for line in GIVEN_UP:
        store.record_search(release_id(store, line), [], GIVE_UP, now - 7200)
        store.log(release_id(store, line), "given_up", f"{line}: gave up after 8 searches", now - 7200)
        store.connection.execute("UPDATE releases SET attempts = 8 WHERE id = ?", (release_id(store, line),))
        store.connection.commit()

    for reason, count in REFUSALS:
        for _ in range(count):
            store.record_refusal(random.choice(USERS), reason, now - random.randint(600, 5 * DAY))

    active = [begin(store, line, username, tracks, now - 1200) for line, username, tracks, _ in DOWNLOADING]

    for rid, (_, _, _, share) in zip(active, DOWNLOADING):
        for file in store.files(store.release(rid).candidate_id):
            store.update_file(file.id, round(file.size * share), "downloading" if share else "queued", None)

    return active


def heartbeat(store: Store, now: float, speed: float) -> None:
    store.set_meta(
        "service",
        {"pid": 4242, "username": "demo", "started_at": now - 7200, "heartbeat_at": now, "download_speed": speed},
    )


def tick(store: Store, active: list[int], now: float) -> list[int]:
    moving = [rid for rid in active if store.release(rid).status == "downloading"][:3]
    step = 2 * MB

    for rid in moving:
        files = store.files(store.release(rid).candidate_id)
        current = next((file for file in files if file.bytes < file.size), None)

        if current is None:
            line = store.release(rid).line
            store.complete(rid, now)
            store.log(rid, "completed", f"{line}: {len(files)} files", now)
            continue

        received = min(current.size, current.bytes + step)
        store.update_file(current.id, received, "complete" if received == current.size else "downloading", None)
        store.mark_progress(rid, now)

    heartbeat(store, now, len(moving) * step / 0.5 * random.uniform(0.8, 1.2))
    return active


def main() -> None:
    home = Path(sys.argv[1])
    seconds = float(sys.argv[2])
    home.mkdir(parents=True, exist_ok=True)
    random.seed(7)
    store = Store(home / "state.db")
    active = seed(store, time.time())
    deadline = time.time() + seconds

    while time.time() < deadline:
        tick(store, active, time.time())
        time.sleep(0.5)


if __name__ == "__main__":
    main()
