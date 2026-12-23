import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .folders import (
    FolderCandidate,
    FolderFile,
    is_partial,
    matches_release,
    skips_tracks,
    stubs,
)
from .releases import ReleaseSpec

ADDED_COLUMNS = {
    "year": "INTEGER",
    "label": "TEXT",
    "catno": "TEXT",
    "upgrade_from": "INTEGER",
    "progress_bytes": "INTEGER",
    "searched_at": "REAL",
    "searches": "INTEGER NOT NULL DEFAULT 0",
    "queued_at": "REAL",
}
STATUSES = ("pending", "found", "downloading", "done", "given_up", "skipped")

SCHEMA = """
CREATE TABLE IF NOT EXISTS releases (
    id INTEGER PRIMARY KEY,
    line TEXT NOT NULL UNIQUE,
    artist TEXT NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL DEFAULT 0,
    last_error TEXT,
    candidate_id INTEGER,
    progress_at REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    completed_at REAL,
    year INTEGER,
    label TEXT,
    catno TEXT,
    upgrade_from INTEGER,
    progress_bytes INTEGER,
    searched_at REAL,
    searches INTEGER NOT NULL DEFAULT 0,
    queued_at REAL
);
CREATE TABLE IF NOT EXISTS candidates (
    id INTEGER PRIMARY KEY,
    release_id INTEGER NOT NULL REFERENCES releases(id),
    username TEXT NOT NULL,
    folder TEXT NOT NULL,
    rank INTEGER NOT NULL,
    files TEXT NOT NULL,
    extension TEXT NOT NULL,
    has_free_slots INTEGER NOT NULL,
    queue_size INTEGER NOT NULL,
    upload_speed INTEGER NOT NULL,
    outcome TEXT,
    outcome_reason TEXT,
    UNIQUE (release_id, username, folder)
);
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY,
    candidate_id INTEGER NOT NULL REFERENCES candidates(id),
    remote_path TEXT NOT NULL,
    local_path TEXT NOT NULL,
    size INTEGER NOT NULL,
    bytes INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'queued',
    reason TEXT,
    UNIQUE (candidate_id, remote_path)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    release_id INTEGER,
    kind TEXT NOT NULL,
    message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rejected_folders (
    id INTEGER PRIMARY KEY,
    release_id INTEGER NOT NULL REFERENCES releases(id),
    username TEXT NOT NULL,
    folder TEXT NOT NULL,
    tracks INTEGER NOT NULL,
    extension TEXT,
    bitrate INTEGER,
    reason TEXT NOT NULL,
    seen_at REAL NOT NULL,
    UNIQUE (release_id, username, folder)
);
CREATE TABLE IF NOT EXISTS refusals (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    username TEXT NOT NULL,
    reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS releases_status ON releases (status, next_attempt_at);
CREATE INDEX IF NOT EXISTS candidates_release ON candidates (release_id, outcome, rank);
CREATE INDEX IF NOT EXISTS files_candidate ON files (candidate_id);
"""


@dataclass(frozen=True, slots=True)
class Release:
    id: int
    line: str
    artist: str
    title: str
    status: str
    attempts: int
    next_attempt_at: float
    last_error: str | None
    candidate_id: int | None
    progress_at: float | None
    created_at: float
    updated_at: float
    completed_at: float | None
    year: int | None
    label: str | None
    catno: str | None
    upgrade_from: int | None
    progress_bytes: int | None
    searched_at: float | None
    searches: int
    queued_at: float | None

    @property
    def spec(self) -> ReleaseSpec:
        return ReleaseSpec(self.line, self.artist, self.title, self.year, self.label, self.catno)


@dataclass(frozen=True, slots=True)
class StoredCandidate:
    id: int
    release_id: int
    username: str
    folder: str
    rank: int
    files: tuple[FolderFile, ...]
    extension: str
    has_free_slots: bool
    queue_size: int
    upload_speed: int
    outcome: str | None
    outcome_reason: str | None


@dataclass(frozen=True, slots=True)
class StoredFile:
    id: int
    candidate_id: int
    remote_path: str
    local_path: str
    size: int
    bytes: int
    state: str
    reason: str | None


@dataclass(frozen=True, slots=True)
class Download:
    release: Release
    candidate: StoredCandidate
    files: list[StoredFile]


@dataclass(frozen=True, slots=True)
class Event:
    at: float
    release_id: int | None
    kind: str
    message: str


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    backoff: tuple[int, ...]
    max_attempts: int


def to_release(row: sqlite3.Row) -> Release:
    return Release(**{key: row[key] for key in Release.__slots__})


def to_candidate(row: sqlite3.Row) -> StoredCandidate:
    return StoredCandidate(
        id=row["id"],
        release_id=row["release_id"],
        username=row["username"],
        folder=row["folder"],
        rank=row["rank"],
        files=tuple(FolderFile(*item) for item in json.loads(row["files"])),
        extension=row["extension"],
        has_free_slots=bool(row["has_free_slots"]),
        queue_size=row["queue_size"],
        upload_speed=row["upload_speed"],
        outcome=row["outcome"],
        outcome_reason=row["outcome_reason"],
    )


def to_file(row: sqlite3.Row) -> StoredFile:
    return StoredFile(**{key: row[key] for key in StoredFile.__slots__})


def encode_files(files: Iterable[FolderFile]) -> str:
    return json.dumps([[file.remote_path, file.size, file.bitrate] for file in files])


def placeholders(values: Iterable[object]) -> str:
    return ", ".join("?" for _ in values)


class Store:
    def __init__(self, path: Path | str):
        self.connection = sqlite3.connect(path, timeout=30, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.add_missing_columns()
        self.connection.executescript(SCHEMA)

    def add_missing_columns(self) -> None:
        existing = {row["name"] for row in self.connection.execute("PRAGMA table_info(releases)")}

        if not existing:
            return

        for name, kind in ADDED_COLUMNS.items():
            if name not in existing:
                self.connection.execute(f"ALTER TABLE releases ADD COLUMN {name} {kind}")

    def close(self) -> None:
        self.connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            yield self.connection
        except BaseException:
            self.connection.execute("ROLLBACK")
            raise
        self.connection.execute("COMMIT")

    def log(self, release_id: int | None, kind: str, message: str, now: float) -> None:
        self.connection.execute(
            "INSERT INTO events (at, release_id, kind, message) VALUES (?, ?, ?, ?)", (now, release_id, kind, message)
        )

    def events(self, limit: int = 50) -> list[Event]:
        rows = self.connection.execute(
            "SELECT at, release_id, kind, message FROM events ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [Event(*row) for row in rows]

    def record_refusal(self, username: str, reason: str, now: float) -> None:
        self.connection.execute("INSERT INTO refusals (at, username, reason) VALUES (?, ?, ?)", (now, username, reason))

    def record_rejections(self, release_id: int, rejections: list[tuple[FolderCandidate, str]], now: float) -> None:
        with self.transaction() as connection:
            connection.executemany(
                "INSERT INTO rejected_folders (release_id, username, folder, tracks, extension, bitrate, reason, "
                "seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (release_id, username, folder) DO UPDATE SET "
                "tracks = excluded.tracks, extension = excluded.extension, bitrate = excluded.bitrate, "
                "reason = excluded.reason, seen_at = excluded.seen_at",
                [
                    (
                        release_id,
                        candidate.username,
                        candidate.folder,
                        candidate.tracks,
                        candidate.extension if candidate.files else None,
                        candidate.bitrate,
                        reason,
                        now,
                    )
                    for candidate, reason in rejections
                ],
            )

    def rejections(self, release_id: int) -> list[dict[str, object]]:
        rows = self.connection.execute(
            "SELECT username, folder, tracks, extension, bitrate, reason, seen_at FROM rejected_folders "
            "WHERE release_id = ? ORDER BY username, folder",
            (release_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def refusals(self, since: float) -> list[dict[str, object]]:
        rows = self.connection.execute(
            "SELECT reason, COUNT(*) AS count, COUNT(DISTINCT username) AS users FROM refusals "
            "WHERE at >= ? GROUP BY reason ORDER BY count DESC, reason",
            (since,),
        ).fetchall()
        return [dict(row) for row in rows]

    def set_meta(self, key: str, value: object) -> None:
        self.connection.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )

    def meta(self, key: str) -> object:
        row = self.connection.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else None

    def add(self, specs: Iterable[ReleaseSpec], now: float) -> int:
        with self.transaction() as connection:
            added = [
                connection.execute(
                    "INSERT OR IGNORE INTO releases (line, artist, title, year, label, catno, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (spec.line, spec.artist, spec.title, spec.year, spec.label, spec.catno, now, now),
                ).rowcount
                for spec in specs
            ]
        return sum(added)

    def release(self, release_id: int) -> Release | None:
        row = self.connection.execute("SELECT * FROM releases WHERE id = ?", (release_id,)).fetchone()
        return to_release(row) if row else None

    def releases(self, statuses: Iterable[str] = ()) -> list[Release]:
        wanted = tuple(statuses)
        where = f"WHERE status IN ({placeholders(wanted)})" if wanted else ""
        rows = self.connection.execute(f"SELECT * FROM releases {where} ORDER BY id", wanted).fetchall()
        return [to_release(row) for row in rows]

    def counts(self) -> dict[str, int]:
        rows = self.connection.execute("SELECT status, COUNT(*) AS total FROM releases GROUP BY status").fetchall()
        found = {row["status"]: row["total"] for row in rows}
        return {status: found.get(status, 0) for status in STATUSES}

    def waiting(self, now: float) -> int:
        return self.connection.execute(
            "SELECT COUNT(*) FROM releases WHERE status = 'pending' AND next_attempt_at > ?", (now,)
        ).fetchone()[0]

    def next_due(self, now: float) -> Release | None:
        row = self.connection.execute(
            "SELECT * FROM releases WHERE next_attempt_at <= ? "
            "AND (status = 'pending' OR (status = 'done' AND upgrade_from IS NOT NULL)) "
            "ORDER BY NOT (status = 'pending' AND attempts = 0), next_attempt_at, id LIMIT 1",
            (now,),
        ).fetchone()
        return to_release(row) if row else None

    def next_idle(self, now: float, gap: float) -> Release | None:
        row = self.connection.execute(
            "SELECT * FROM releases WHERE status IN ('pending', 'given_up') "
            "AND (searched_at IS NULL OR searched_at <= ?) "
            "ORDER BY searched_at IS NOT NULL, searched_at, id LIMIT 1",
            (now - gap,),
        ).fetchone()
        return to_release(row) if row else None

    def candidates(self, release_id: int) -> list[StoredCandidate]:
        rows = self.connection.execute(
            "SELECT * FROM candidates WHERE release_id = ? ORDER BY rank", (release_id,)
        ).fetchall()
        return [to_candidate(row) for row in rows]

    def candidate(self, candidate_id: int) -> StoredCandidate:
        return to_candidate(
            self.connection.execute("SELECT * FROM candidates WHERE id = ?", (candidate_id,)).fetchone()
        )

    def files(self, candidate_id: int) -> list[StoredFile]:
        rows = self.connection.execute(
            "SELECT * FROM files WHERE candidate_id = ? ORDER BY remote_path", (candidate_id,)
        ).fetchall()
        return [to_file(row) for row in rows]

    def schedule_retry(
        self, connection: sqlite3.Connection, release_id: int, reason: str, policy: RetryPolicy, now: float
    ) -> str:
        attempts, completed_at = connection.execute(
            "SELECT attempts, completed_at FROM releases WHERE id = ?", (release_id,)
        ).fetchone()
        exhausted = 0 < policy.max_attempts <= attempts
        delay = policy.backoff[min(max(attempts - 1, 0), len(policy.backoff) - 1)]

        if completed_at is not None:
            connection.execute(
                "UPDATE releases SET status = 'done', next_attempt_at = ?, updated_at = ?, "
                "candidate_id = (SELECT id FROM candidates WHERE release_id = ? AND outcome = 'done'), "
                "upgrade_from = CASE WHEN ? THEN NULL ELSE upgrade_from END WHERE id = ?",
                (now + delay, now, release_id, exhausted, release_id),
            )
            return "done"

        status = "given_up" if exhausted else "pending"
        connection.execute(
            "UPDATE releases SET status = ?, next_attempt_at = ?, last_error = ?, candidate_id = NULL, "
            "updated_at = ? WHERE id = ?",
            (status, now + delay, reason, now, release_id),
        )
        return status

    def record_search(
        self, release_id: int, candidates: list[FolderCandidate], policy: RetryPolicy, now: float, extra: bool = False
    ) -> str:
        with self.transaction() as connection:
            connection.execute(
                "UPDATE releases SET attempts = attempts + ?, searches = searches + 1, searched_at = ?, updated_at = ? "
                "WHERE id = ?",
                (0 if extra else 1, now, now, release_id),
            )
            connection.execute(
                "UPDATE candidates SET outcome = 'stale' WHERE release_id = ? AND outcome IS NULL", (release_id,)
            )

            for rank, candidate in enumerate(candidates):
                connection.execute(
                    "INSERT INTO candidates (release_id, username, folder, rank, files, extension, has_free_slots, "
                    "queue_size, upload_speed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT (release_id, username, folder) DO UPDATE SET rank = excluded.rank, "
                    "files = excluded.files, extension = excluded.extension, "
                    "has_free_slots = excluded.has_free_slots, queue_size = excluded.queue_size, "
                    "upload_speed = excluded.upload_speed, outcome = NULL, outcome_reason = NULL "
                    "WHERE candidates.outcome IS NOT 'done' AND candidates.outcome IS NOT 'rejected'",
                    (
                        release_id,
                        candidate.username,
                        candidate.folder,
                        rank,
                        encode_files(candidate.files),
                        candidate.extension,
                        candidate.has_free_slots,
                        candidate.queue_size,
                        candidate.upload_speed,
                    ),
                )

            usable = connection.execute(
                "SELECT COUNT(*) FROM candidates WHERE release_id = ? AND outcome IS NULL", (release_id,)
            ).fetchone()[0]

            if not usable and extra:
                return connection.execute("SELECT status FROM releases WHERE id = ?", (release_id,)).fetchone()[0]

            if not usable:
                reason = "only folders already tried" if candidates else "no matching folders"
                return self.schedule_retry(connection, release_id, reason, policy, now)

            connection.execute(
                "UPDATE releases SET status = 'found', last_error = NULL WHERE id = ?",
                (release_id,),
            )
            return "found"

    def next_download(self, busy_users: Iterable[str]) -> tuple[Release, StoredCandidate] | None:
        busy = tuple(busy_users)
        exclusion = f"AND c.username NOT IN ({placeholders(busy)})" if busy else ""
        row = self.connection.execute(
            "SELECT c.id AS candidate_id, r.id AS release_id FROM candidates c "
            "JOIN releases r ON r.id = c.release_id "
            f"WHERE r.status = 'found' AND c.outcome IS NULL {exclusion} "
            "ORDER BY r.id, c.rank LIMIT 1",
            busy,
        ).fetchone()

        if row is None:
            return None

        release = self.release(row["release_id"])
        return (release, self.candidate(row["candidate_id"])) if release else None

    def start_download(self, release_id: int, candidate_id: int, files: list[tuple[str, str, int]], now: float) -> None:
        with self.transaction() as connection:
            connection.execute("DELETE FROM files WHERE candidate_id = ?", (candidate_id,))
            connection.executemany(
                "INSERT INTO files (candidate_id, remote_path, local_path, size) VALUES (?, ?, ?, ?)",
                [(candidate_id, remote, local, size) for remote, local, size in files],
            )
            connection.execute("UPDATE candidates SET outcome = 'active' WHERE id = ?", (candidate_id,))
            connection.execute(
                "UPDATE releases SET status = 'downloading', candidate_id = ?, progress_at = ?, progress_bytes = 0, "
                "queued_at = NULL, updated_at = ? "
                "WHERE id = ?",
                (candidate_id, now, now, release_id),
            )

    def downloads(self) -> list[Download]:
        return [
            Download(release, candidate, self.files(candidate.id))
            for release in self.releases(["downloading"])
            if release.candidate_id is not None
            for candidate in [self.candidate(release.candidate_id)]
        ]

    def update_file(self, file_id: int, received: int, state: str, reason: str | None) -> None:
        self.connection.execute(
            "UPDATE files SET bytes = ?, state = ?, reason = ? WHERE id = ?", (received, state, reason, file_id)
        )

    def relocate(self, candidate_id: int, old: str, new: str) -> None:
        self.connection.execute(
            "UPDATE files SET local_path = ? || substr(local_path, ?) "
            "WHERE candidate_id = ? AND substr(local_path, 1, ?) = ?",
            (new, len(old) + 1, candidate_id, len(old), old),
        )

    def mark_queued(self, release_id: int, now: float) -> None:
        self.connection.execute(
            "UPDATE releases SET queued_at = ?, updated_at = ? WHERE id = ? AND queued_at IS NULL",
            (now, now, release_id),
        )

    def mark_progress(self, release_id: int, now: float, received: int) -> None:
        self.connection.execute(
            "UPDATE releases SET progress_at = ?, progress_bytes = ?, updated_at = ? WHERE id = ?",
            (now, received, now, release_id),
        )

    def shift_progress_clocks(self, seconds: float) -> None:
        self.connection.execute(
            "UPDATE releases SET progress_at = progress_at + ? WHERE status = 'downloading'", (seconds,)
        )

    def complete(self, release_id: int, now: float, upgrade_from: int | None = None, upgrade_at: float = 0) -> None:
        with self.transaction() as connection:
            connection.execute(
                "UPDATE candidates SET outcome = 'replaced' WHERE release_id = ? AND outcome = 'done'", (release_id,)
            )
            connection.execute(
                "UPDATE candidates SET outcome = 'done' WHERE id = (SELECT candidate_id FROM releases WHERE id = ?)",
                (release_id,),
            )
            connection.execute(
                "UPDATE releases SET status = 'done', completed_at = ?, updated_at = ?, last_error = NULL, "
                "upgrade_from = ?, attempts = 0, searches = 0, next_attempt_at = ? WHERE id = ?",
                (now, now, upgrade_from, upgrade_at, release_id),
            )

    def fail_download(self, release_id: int, reason: str, policy: RetryPolicy, now: float) -> str:
        with self.transaction() as connection:
            connection.execute(
                "UPDATE candidates SET outcome = 'failed', outcome_reason = ? WHERE release_id = ? "
                "AND username = (SELECT c.username FROM candidates c JOIN releases r ON r.candidate_id = c.id "
                "WHERE r.id = ?) AND (outcome IS NULL OR id = (SELECT candidate_id FROM releases WHERE id = ?))",
                (reason, release_id, release_id, release_id),
            )
            remaining = connection.execute(
                "SELECT COUNT(*) FROM candidates WHERE release_id = ? AND outcome IS NULL", (release_id,)
            ).fetchone()[0]

            if remaining == 0:
                return self.schedule_retry(connection, release_id, reason, policy, now)

            connection.execute(
                "UPDATE releases SET status = 'found', candidate_id = NULL, last_error = ?, updated_at = ? "
                "WHERE id = ?",
                (reason, now, release_id),
            )
            return "found"

    def reject_candidate(self, candidate_id: int, reason: str, policy: RetryPolicy, now: float) -> str:
        with self.transaction() as connection:
            release_id = connection.execute(
                "UPDATE candidates SET outcome = 'rejected', outcome_reason = ? WHERE id = ? RETURNING release_id",
                (reason, candidate_id),
            ).fetchone()[0]
            remaining = connection.execute(
                "SELECT COUNT(*) FROM candidates WHERE release_id = ? AND outcome IS NULL", (release_id,)
            ).fetchone()[0]
            return "found" if remaining else self.schedule_retry(connection, release_id, reason, policy, now)

    def failed_from(self, username: str) -> list[int]:
        rows = self.connection.execute(
            "SELECT DISTINCT release_id FROM candidates WHERE username = ? AND outcome = 'failed'", (username,)
        )
        return [row[0] for row in rows]

    def retry(self, release_ids: Iterable[int], now: float) -> int:
        ids = tuple(release_ids)
        return self.connection.execute(
            "UPDATE releases SET status = 'pending', attempts = 0, searches = 0, next_attempt_at = 0, last_error = NULL, "
            f"updated_at = ? WHERE id IN ({placeholders(ids)}) AND status IN ('pending', 'given_up', 'skipped')",
            (now, *ids),
        ).rowcount

    def skip(self, release_ids: Iterable[int], now: float) -> int:
        ids = tuple(release_ids)
        return self.connection.execute(
            f"UPDATE releases SET status = 'skipped', updated_at = ? WHERE id IN ({placeholders(ids)}) "
            "AND status IN ('pending', 'found', 'given_up')",
            (now, *ids),
        ).rowcount

    def want_upgrades(self, release_ids: Iterable[int], now: float) -> int:
        releases = [release for release in map(self.release, release_ids) if release and release.status == "done"]
        chosen = [(release, self.files(release.candidate_id)) for release in releases if release.candidate_id]
        with self.transaction() as connection:
            for release, files in chosen:
                connection.execute(
                    "UPDATE releases SET upgrade_from = ?, attempts = 0, searches = 0, next_attempt_at = ?, updated_at = ? WHERE id = ?",
                    (len(files) - stubs([(file.remote_path, file.size) for file in files]), now, now, release.id),
                )
        return len(chosen)

    def upgrading(self) -> int:
        return self.connection.execute("SELECT COUNT(*) FROM releases WHERE upgrade_from IS NOT NULL").fetchone()[0]

    def copy_sizes(self, release: Release) -> list[int]:
        return [
            len(candidate.files)
            for candidate in self.candidates(release.id)
            if candidate.outcome != "rejected"
            and matches_release(release.spec, FolderCandidate(candidate.username, candidate.folder, (), True, 0, 0))
        ]

    def partials(self) -> list[int]:
        return [
            release.id
            for release in self.releases(["done"])
            if release.candidate_id is not None
            and (
                is_partial(len(self.files(release.candidate_id)), self.copy_sizes(release))
                or skips_tracks([file.name for file in self.candidate(release.candidate_id).files])
                or len(self.files(release.candidate_id)) == 1
                or stubs([(file.remote_path, file.size) for file in self.files(release.candidate_id)]) > 0
            )
        ]

    def downloaded_bytes(self) -> int:
        return self.connection.execute(
            "SELECT COALESCE(SUM(f.bytes), 0) FROM files f JOIN candidates c ON c.id = f.candidate_id "
            "WHERE c.outcome IN ('done', 'active')"
        ).fetchone()[0]
