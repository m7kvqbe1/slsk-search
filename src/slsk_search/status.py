import math
from datetime import UTC, datetime

from .store import Download, Release, Store

HEARTBEAT_GRACE = 60
RECENT_LIMIT = 20
EVENT_LIMIT = 40
REFUSAL_WINDOW = 7 * 86_400


def iso(timestamp: float | None) -> str | None:
    return datetime.fromtimestamp(timestamp, UTC).isoformat(timespec="seconds") if timestamp else None


def human_bytes(size: float) -> str:
    units = ("B", "KB", "MB", "GB", "TB")
    exponent = 0 if size < 1024 else min(len(units) - 1, int(math.log(size, 1024)))
    scaled = size / 1024**exponent
    return f"{scaled:.0f} {units[exponent]}" if exponent == 0 else f"{scaled:.1f} {units[exponent]}"


def service_status(store: Store, now: float) -> dict[str, object]:
    service = store.meta("service") or {}
    heartbeat = service.get("heartbeat_at") or 0
    return {
        "running": now - heartbeat < HEARTBEAT_GRACE,
        "pid": service.get("pid"),
        "username": service.get("username"),
        "started_at": iso(service.get("started_at")),
        "heartbeat_at": iso(heartbeat),
        "download_speed": service.get("download_speed", 0) if now - heartbeat < HEARTBEAT_GRACE else 0,
    }


def active_entry(download: Download, now: float) -> dict[str, object]:
    files = download.files
    states = {file.state for file in files}
    return {
        "id": download.release.id,
        "release": download.release.line,
        "username": download.candidate.username,
        "folder": download.candidate.folder,
        "files_done": sum(file.state == "complete" for file in files),
        "files_total": len(files),
        "received": sum(file.bytes for file in files),
        "size": sum(file.size for file in files),
        "state": "downloading" if "downloading" in states else "queued",
        "idle_seconds": round(now - (download.release.progress_at or now)),
    }


def problem_entry(release: Release) -> dict[str, object]:
    return {
        "id": release.id,
        "release": release.line,
        "status": "given_up" if release.status == "given_up" else "waiting",
        "attempts": release.attempts,
        "next_attempt_at": iso(release.next_attempt_at) if release.status == "pending" else None,
        "last_error": release.last_error,
    }


def build_status(store: Store, now: float) -> dict[str, object]:
    counts = store.counts()
    done = sorted(store.releases(["done"]), key=lambda release: release.completed_at or 0, reverse=True)
    problems = [
        release
        for release in store.releases(["pending", "given_up"])
        if release.status == "given_up" or release.attempts > 0
    ]
    return {
        "generated_at": iso(now),
        "service": service_status(store, now),
        "totals": {
            "releases": sum(counts.values()),
            **counts,
            "waiting_retry": store.waiting(now),
            "upgrading": store.upgrading(),
            "downloaded_bytes": store.downloaded_bytes(),
        },
        "active": [active_entry(download, now) for download in store.downloads()],
        "recent": [
            {"id": release.id, "release": release.line, "completed_at": iso(release.completed_at)}
            for release in done[:RECENT_LIMIT]
        ],
        "problems": [problem_entry(release) for release in problems],
        "refusals": store.refusals(now - REFUSAL_WINDOW),
        "events": [
            {"at": iso(event.at), "release_id": event.release_id, "kind": event.kind, "message": event.message}
            for event in store.events(EVENT_LIMIT)
        ],
    }


def format_refusals(refusals: list[dict[str, object]]) -> list[str]:
    if not refusals:
        return []

    summary = ", ".join(
        f"{item['reason']} ×{item['count']} ({item['users']} {'user' if item['users'] == 1 else 'users'})"
        for item in refusals
    )
    return [f"Refused in the last 7 days: {summary}"]


def format_status(status: dict[str, object]) -> str:
    service = status["service"]
    totals = status["totals"]
    state = f"running as {service['username']} (pid {service['pid']})" if service["running"] else "not running"
    lines = [
        f"Service: {state}, {human_bytes(service['download_speed'])}/s",
        (
            f"Releases: {totals['releases']} total, {totals['done']} done "
            f"({totals['upgrading']} looking for a fuller copy), {totals['downloading']} downloading, "
            f"{totals['found']} found, {totals['pending']} pending ({totals['waiting_retry']} waiting to retry), "
            f"{totals['given_up']} given up, {totals['skipped']} skipped"
        ),
        f"Downloaded: {human_bytes(totals['downloaded_bytes'])}",
        *format_refusals(status["refusals"]),
        *(
            f"  ↓ [{item['id']}] {item['release']} from {item['username']}: {item['files_done']}/{item['files_total']} "
            f"files, {human_bytes(item['received'])}/{human_bytes(item['size'])} ({item['state']})"
            for item in status["active"]
        ),
        *(
            f"  ! [{item['id']}] {item['release']}: {item['status']} after {item['attempts']} searches, "
            f"{item['last_error']}"
            for item in status["problems"][:10]
        ),
    ]
    return "\n".join(lines)
