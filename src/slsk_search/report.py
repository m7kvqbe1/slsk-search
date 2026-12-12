import csv
import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .matches import Match


@dataclass(frozen=True, slots=True)
class QueryReport:
    query: str
    users: int
    files: int
    matches: list[Match]


CSV_FIELDS = ["query", "rank", *(field.name for field in fields(Match))]


def write_json(path: Path, reports: list[QueryReport]) -> None:
    path.write_text(json.dumps([asdict(report) for report in reports], indent=2), encoding="utf-8")


def csv_rows(reports: list[QueryReport]) -> list[dict[str, object]]:
    return [
        {"query": report.query, "rank": position, **asdict(match)}
        for report in reports
        for position, match in enumerate(report.matches, start=1)
    ]


def write_csv(path: Path, reports: list[QueryReport]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(csv_rows(reports))


def describe(match: Match) -> str:
    quality = f"{match.bitrate} kbps" if match.bitrate else match.extension
    slot = "free slot" if match.has_free_slots else f"queue {match.queue_size}"
    return f"{match.filename} ({quality}, {match.size_bytes / 1_048_576:.1f} MB) from {match.username}, {slot}"


def summary_line(report: QueryReport) -> str:
    best = describe(report.matches[0]) if report.matches else "no matches"
    return f"{report.query}: {report.files} files from {report.users} users, best: {best}"
