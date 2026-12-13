from collections import Counter
from datetime import UTC, datetime, timedelta

from .status import build_status
from .store import Store

DAILY_WINDOW = 14
BYTES_PER_MB = 1024**2
BYTES_PER_GB = 1024**3


def day_of(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, UTC).date().isoformat()


def daily_completions(store: Store, now: float) -> list[dict[str, object]]:
    counts = Counter(day_of(release.completed_at) for release in store.releases(["done"]) if release.completed_at)
    today = datetime.fromtimestamp(now, UTC).date()
    days = [(today - timedelta(days=offset)).isoformat() for offset in reversed(range(DAILY_WINDOW))]
    return [{"day": day, "completed": counts.get(day, 0)} for day in days]


def totals_row(status: dict[str, object]) -> dict[str, object]:
    totals = status["totals"]
    service = status["service"]
    queued = totals["pending"] - totals["waiting_retry"] + totals["found"]
    return {
        "releases": totals["releases"],
        "done": totals["done"],
        "downloading": totals["downloading"],
        "queued": queued,
        "waiting_retry": totals["waiting_retry"],
        "given_up": totals["given_up"],
        "skipped": totals["skipped"],
        "downloaded_gb": round(totals["downloaded_bytes"] / BYTES_PER_GB, 2),
        "speed_kb_s": round(service["download_speed"] / 1024),
        "service": "running" if service["running"] else "stopped",
        "username": service["username"],
        "heartbeat_at": service["heartbeat_at"],
    }


def active_row(item: dict[str, object]) -> dict[str, object]:
    size = item["size"] or 0
    return {
        "id": item["id"],
        "release": item["release"],
        "username": item["username"],
        "files": f"{item['files_done']}/{item['files_total']}",
        "percent": round(100 * item["received"] / size) if size else 0,
        "size_mb": round(size / BYTES_PER_MB, 1),
        "state": item["state"],
        "idle_minutes": round(item["idle_seconds"] / 60),
    }


def snapshot(store: Store, now: float) -> dict[str, object]:
    status = build_status(store, now)
    return {
        "generated_at": status["generated_at"],
        "totals": [totals_row(status)],
        "active": [active_row(item) for item in status["active"]],
        "problems": status["problems"],
        "recent": status["recent"],
        "daily": daily_completions(store, now),
        "refusals": status["refusals"],
        "events": [
            {"at": event["at"], "kind": event["kind"], "message": event["message"]} for event in status["events"]
        ],
    }
