import asyncio
import logging
import os
import shutil
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path

from .challenges import answer
from .config import Config
from .folders import (
    FolderCandidate,
    FolderFile,
    is_partial,
    matches_release,
    rank_folders,
    rejected_folders,
    release_files,
    single_format,
    skips_tracks,
    stubs,
)
from .network import Gateway, TransferStatus
from .releases import UNSAFE_PATH_CHARACTERS, tokens
from .store import Download, Release, RetryPolicy, Store, StoredCandidate, StoredFile

logger = logging.getLogger(__name__)

MONITOR_INTERVAL = 5
GATEWAY_TIMEOUT = 60
UPGRADES_DIR = ".upgrades"
MIN_PROGRESS = 1_000_000
IDLE_SEARCH_POLL = 30
FAILED_STATES = frozenset({"failed", "aborted"})


def safe_filename(name: str) -> str:
    return UNSAFE_PATH_CHARACTERS.sub("_", name).strip(" .") or "untitled"


def remembered(file: StoredFile) -> TransferStatus | None:
    return TransferStatus(file.state, file.bytes, file.reason) if file.state == "complete" else None


def on_disk(file: StoredFile) -> TransferStatus | None:
    local = Path(file.local_path)
    return (
        TransferStatus("complete", file.size, None) if local.is_file() and local.stat().st_size == file.size else None
    )


def upgrading(release: Release) -> bool:
    return release.completed_at is not None


def unused(path: Path) -> Path:
    return next(
        candidate
        for number in count(1)
        for candidate in [path if number == 1 else path.with_name(f"{path.name} ({number})")]
        if not candidate.exists()
    )


async def bounded(step: Awaitable[None], what: str) -> None:
    try:
        await asyncio.wait_for(step, GATEWAY_TIMEOUT)
    except TimeoutError:
        logger.warning("%s took over %s s, carrying on", what, GATEWAY_TIMEOUT)


async def wait(stop: asyncio.Event, seconds: float) -> None:
    with suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), seconds)


@dataclass
class Service:
    store: Store
    gateway: Gateway
    config: Config
    clock: Callable[[], float] = time.time
    started_at: float = field(default_factory=time.time)
    username: str = ""
    answered: set[str] = field(default_factory=set)

    @property
    def policy(self) -> RetryPolicy:
        return RetryPolicy(self.config.retry_backoff, self.config.max_attempts)

    @property
    def shares_downloads(self) -> bool:
        downloads = self.config.downloads_dir.resolve()
        return any(downloads.is_relative_to(shared.resolve()) for shared in self.config.shared_dirs)

    def log(self, release_id: int | None, kind: str, message: str) -> None:
        logger.info("%s: %s", kind, message)
        self.store.log(release_id, kind, message, self.clock())

    async def search_next(self) -> Release | None:
        now = self.clock()
        due = self.store.next_due(now)
        release = due or self.store.next_idle(now, self.policy.backoff[0])

        if release is None:
            return None

        if not tokens(release.spec.query):
            self.store.skip([release.id], self.clock())
            self.log(release.id, "skipped", f"{release.line}: nothing to search for")
            return release

        queries = release.spec.queries
        query = queries[release.searches % len(queries)]
        limit = self.config.search_window + GATEWAY_TIMEOUT

        try:
            results = await asyncio.wait_for(self.gateway.search(query, self.config.search_window), limit)
        except TimeoutError:
            logger.warning("searching for %s took over %s s, carrying on", query, round(limit))
            return release

        ranked = rank_folders(
            release.spec, results, self.config.formats, self.config.min_bitrate, self.config.max_candidates
        )
        held = release.upgrade_from or 0
        candidates = [candidate for candidate in ranked if candidate.tracks > held] if upgrading(release) else ranked
        status = self.store.record_search(release.id, candidates, self.policy, self.clock(), extra=due is None)

        if not candidates and not upgrading(release):
            rejected = rejected_folders(release.spec, results, self.config.formats, self.config.min_bitrate)
            self.store.record_rejections(release.id, rejected, self.clock())

        self.log(release.id, "searched", f"{release.line}: {self.summary(release, candidates, len(results))}")

        if status == "given_up" and release.status != "given_up":
            self.log(release.id, "given_up", f"{release.line}: gave up after {release.attempts + 1} searches")

        searched = self.store.release(release.id)

        if upgrading(release) and searched is not None and searched.upgrade_from is None:
            self.log(release.id, "kept", f"{release.line}: keeping the {held}-track copy")

        return release

    @staticmethod
    def summary(release: Release, candidates: list[FolderCandidate], replies: int) -> str:
        users = len({candidate.username for candidate in candidates})
        kind = "fuller folders" if upgrading(release) else "folders"

        if candidates:
            return f"{len(candidates)} {kind} from {users} users"

        return (
            f"nothing fuller than the {release.upgrade_from}-track copy"
            if upgrading(release)
            else f"no matching folders ({replies} users replied)"
        )

    def local_plan(self, release: Release, files: list[FolderFile]) -> list[tuple[str, str, int]]:
        root = self.config.downloads_dir / UPGRADES_DIR if upgrading(release) else self.config.downloads_dir
        target = root / release.spec.directory_name
        return [(file.remote_path, str(target / safe_filename(file.name)), file.size) for file in files]

    async def listing(self, candidate: StoredCandidate) -> list[FolderFile] | None:
        try:
            return await asyncio.wait_for(
                self.gateway.list_folder(candidate.username, candidate.folder), GATEWAY_TIMEOUT
            )
        except TimeoutError:
            logger.warning("listing %s took over %s s, using the search results", candidate.folder, GATEWAY_TIMEOUT)
            return None

    async def start(self, release: Release, candidate: StoredCandidate) -> bool:
        listed = await self.listing(candidate)
        audio = release_files(release.spec, single_format(listed or candidate.files, self.config.formats))

        if not audio:
            return False

        plan = self.local_plan(release, audio)
        self.store.start_download(release.id, candidate.id, plan, self.clock())

        for remote_path, local_path, _ in plan:
            await bounded(self.gateway.download(candidate.username, remote_path, local_path), f"queueing {remote_path}")

        self.log(release.id, "started", f"{release.line}: {len(plan)} files from {candidate.username}")
        return True

    def reject(self, release: Release, candidate: StoredCandidate, reason: str) -> None:
        status = self.store.reject_candidate(candidate.id, reason, self.policy, self.clock())
        next_step = "trying next source" if status == "found" else "searching again later"
        self.log(release.id, "rejected", f"{release.line}: {candidate.folder} {reason}, {next_step}")

    @staticmethod
    def still_matches(release: Release, candidate: StoredCandidate) -> bool:
        found = FolderCandidate(candidate.username, candidate.folder, candidate.files, True, 0, 0)
        return matches_release(release.spec, found)

    async def start_downloads(self) -> int:
        active = self.store.downloads()
        busy = {download.candidate.username for download in active}
        slots = self.config.max_active_releases - len(active)
        started = 0

        while started < slots:
            choice = self.store.next_download(busy)

            if choice is None:
                break

            release, candidate = choice

            if not self.still_matches(release, candidate):
                self.reject(release, candidate, "no longer matches")
                continue

            if not await self.start(release, candidate):
                self.reject(release, candidate, "has no usable audio files")
                continue

            busy.add(candidate.username)
            started += 1

        return started

    def remove_local_files(self, download: Download) -> None:
        root = self.config.downloads_dir.resolve()

        for file in download.files:
            path = Path(file.local_path)

            if path.resolve().is_relative_to(root):
                path.unlink(missing_ok=True)

        directories = {Path(file.local_path).parent for file in download.files}

        for directory in directories:
            with suppress(OSError):
                directory.rmdir()

    async def fail(self, download: Download, reason: str) -> None:
        for file in download.files:
            await bounded(
                self.gateway.discard(download.candidate.username, file.remote_path), f"releasing {file.remote_path}"
            )

        self.remove_local_files(download)
        status = self.store.fail_download(download.release.id, reason, self.policy, self.clock())
        next_step = {
            "found": "trying next source",
            "pending": "searching again later",
            "done": f"keeping the {download.release.upgrade_from}-track copy",
        }.get(status, "giving up")
        self.log(
            download.release.id,
            "failed",
            f"{download.release.line}: {download.candidate.username} {reason}, {next_step}",
        )

    async def complete(self, download: Download) -> None:
        for file in download.files:
            await bounded(
                self.gateway.discard(download.candidate.username, file.remote_path), f"releasing {file.remote_path}"
            )

        release = download.release
        replaced = upgrading(release) and self.swap_in(download)
        tracks = len(download.files)
        names = [file.name for file in download.candidate.files]
        broken = stubs([(file.remote_path, file.size) for file in download.files])
        missing = is_partial(tracks, self.store.copy_sizes(release)) or skips_tracks(names) or tracks == 1 or broken > 0
        upgrade_from = tracks - broken if missing else None
        upgrade_at = self.clock() + self.policy.backoff[0] if upgrade_from else 0
        self.store.complete(release.id, self.clock(), upgrade_from, upgrade_at)
        detail = f", replacing the {release.upgrade_from}-track copy" if replaced else ""
        self.log(release.id, "completed", f"{release.line}: {tracks} files{detail}")

        if self.shares_downloads:
            await self.share()

    def swap_in(self, download: Download) -> bool:
        name = download.release.spec.directory_name
        final = self.config.downloads_dir / name
        staged = self.config.downloads_dir / UPGRADES_DIR / name

        if not staged.exists():
            return False

        if final.exists():
            retired = unused(self.config.replaced_dir / name)
            retired.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(final, retired)

            for kept in self.store.candidates(download.release.id):
                if kept.outcome == "done":
                    self.store.relocate(kept.id, str(final), str(retired))

        shutil.move(staged, final)
        self.store.relocate(download.candidate.id, str(staged), str(final))
        return True

    async def share(self) -> None:
        stats = await self.guarded("rescan shares", self.gateway.rescan_shares)

        if stats:
            folders, files = stats
            self.log(None, "shared", f"Sharing {files} files in {folders} folders")

    async def refresh(self, download: Download) -> list[TransferStatus]:
        username = download.candidate.username
        statuses = [
            remembered(file) or on_disk(file) or self.gateway.transfer_status(username, file.remote_path)
            for file in download.files
        ]

        for file, status in zip(download.files, statuses):
            if status is None or status.state == "incomplete":
                await bounded(
                    self.gateway.download(username, file.remote_path, file.local_path), f"requeueing {file.remote_path}"
                )

            if status is not None and (status.received, status.state, status.reason) != (
                file.bytes,
                file.state,
                file.reason,
            ):
                self.store.update_file(file.id, status.received, status.state, status.reason)

        return [status or TransferStatus("queued", file.bytes, None) for file, status in zip(download.files, statuses)]

    async def check(self, download: Download) -> None:
        if not self.still_matches(download.release, download.candidate):
            await self.fail(download, "no longer matches")
            return

        now = self.clock()
        statuses = await self.refresh(download)
        failures = [status for status in statuses if status.state in FAILED_STATES]
        received = sum(status.received for status in statuses)
        started = any(status.received > 0 or status.state == "complete" for status in statuses)
        first_bytes = started and not download.release.progress_bytes
        progressed = received >= (download.release.progress_bytes or 0) + MIN_PROGRESS or first_bytes
        idle_for = 0 if first_bytes else now - (download.release.progress_at or now)

        if progressed:
            self.store.mark_progress(download.release.id, now, received)

        if all(status.state == "complete" for status in statuses):
            await self.complete(download)
            return

        if failures:
            reason = failures[0].reason or failures[0].state
            self.store.record_refusal(download.candidate.username, reason, now)
            await self.fail(download, reason)
            return

        queued = download.release.queued_at is not None or any(status.remotely_queued for status in statuses)

        if queued and download.release.queued_at is None:
            self.store.mark_queued(download.release.id, now)
        start_timeout = self.config.queued_timeout if queued else self.config.start_timeout

        if not started:
            if idle_for > start_timeout:
                await self.fail(download, f"didn't start within {round(start_timeout / 60)} min")
            return

        if not progressed and idle_for > self.config.stall_timeout:
            await self.fail(download, f"stalled for {round(idle_for / 60)} min")

    async def monitor(self) -> None:
        for download in self.store.downloads():
            await self.check(download)

    async def read_messages(self) -> None:
        for sender, text in self.gateway.messages():
            self.log(None, "message", f"{sender}: {text}")
            word = answer(text)

            if word and sender not in self.answered:
                await self.reply(sender, word)

    async def reply(self, sender: str, word: str) -> None:
        self.answered.add(sender)
        await self.gateway.send_message(sender, word)
        self.log(None, "answered", f"{sender}: {word}")
        self.store.retry(self.store.failed_from(sender), self.clock())

    def heartbeat(self) -> None:
        self.store.set_meta(
            "service",
            {
                "pid": os.getpid(),
                "username": self.username,
                "started_at": self.started_at,
                "heartbeat_at": self.clock(),
                "download_speed": self.gateway.download_speed(),
            },
        )

    def finished(self) -> bool:
        counts = self.store.counts()
        return counts["found"] == 0 and counts["downloading"] == 0 and self.store.next_due(self.clock()) is None

    async def guarded(self, name: str, step: Callable[[], Awaitable[object]]) -> object:
        try:
            return await step()
        except Exception as error:
            logger.exception("%s failed", name)
            self.store.log(None, "error", f"{name}: {error!r}", self.clock())
            return None

    async def search_loop(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            searched = await self.guarded("search", self.search_next)
            await wait(stop, self.config.search_interval if searched else IDLE_SEARCH_POLL)

    async def download_loop(self, stop: asyncio.Event, until_done: bool) -> None:
        while not stop.is_set():
            await self.guarded("monitor", self.monitor)
            await self.guarded("start downloads", self.start_downloads)
            await self.guarded("messages", self.read_messages)

            if until_done and self.finished():
                stop.set()

            await wait(stop, MONITOR_INTERVAL)

    async def heartbeat_loop(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            self.heartbeat()
            await wait(stop, MONITOR_INTERVAL)

    def downtime(self) -> float:
        previous = self.store.meta("service") or {}
        last_seen = previous.get("heartbeat_at") or previous.get("stopped_at")
        return max(0.0, self.clock() - last_seen) if last_seen else 0.0

    async def run(self, stop: asyncio.Event, username: str, until_done: bool = False) -> None:
        self.username = username
        self.store.shift_progress_clocks(self.downtime())
        self.log(None, "service", f"started as {username}")
        try:
            async with asyncio.TaskGroup() as group:
                group.create_task(self.search_loop(stop))
                group.create_task(self.download_loop(stop, until_done))
                group.create_task(self.heartbeat_loop(stop))
        finally:
            self.store.set_meta(
                "service", {**(self.store.meta("service") or {}), "heartbeat_at": None, "stopped_at": self.clock()}
            )
            self.log(None, "service", "stopped")
