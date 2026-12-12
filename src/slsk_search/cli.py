import argparse
import asyncio
import getpass
import logging
import os
import sys
from pathlib import Path

from aioslsk.exceptions import AuthenticationError
from aioslsk.search.model import SearchResult

from .matches import Criteria, rank, to_matches
from .network import build_settings, connected_client, search_all
from .queries import read_queries
from .report import QueryReport, summary_line, write_csv, write_json


def parse_formats(value: str) -> tuple[str, ...]:
    return tuple(part.strip().lstrip(".").lower() for part in value.split(",") if part.strip())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="slsk-search",
        description="Search Soulseek for every line in a file and write ranked results to JSON and CSV.",
    )
    parser.add_argument("queries", type=Path, help="file with one search per line, or - for stdin")
    parser.add_argument("-o", "--output", type=Path, default=Path("results"), help="output prefix (default: results)")
    parser.add_argument("--window", type=float, default=15, help="seconds to collect results per search (default: 15)")
    parser.add_argument("--concurrency", type=int, default=3, help="searches in flight at once (default: 3)")
    parser.add_argument("--limit", type=int, default=10, help="matches kept per search (default: 10)")
    parser.add_argument(
        "--formats", type=parse_formats, default=(), help="allowed extensions in preference order, e.g. flac,mp3"
    )
    parser.add_argument("--min-bitrate", type=int, default=0, help="drop files reporting a lower bitrate")
    parser.add_argument("--free-slots-only", action="store_true", help="only keep users with a free upload slot")
    parser.add_argument("--port", type=int, default=60000, help="listening port (default: 60000)")
    parser.add_argument("--no-upnp", action="store_true", help="don't ask the router to forward the listening port")
    parser.add_argument("-v", "--verbose", action="store_true", help="show aioslsk debug logging")
    return parser


def read_credentials() -> tuple[str, str]:
    username = os.environ.get("SLSK_USERNAME") or input("Soulseek username: ")
    password = os.environ.get("SLSK_PASSWORD") or getpass.getpass("Soulseek password: ")
    return username, password


def build_report(query: str, results: list[SearchResult], criteria: Criteria) -> QueryReport:
    matches = to_matches(results)
    return QueryReport(
        query=query,
        users=len({result.username for result in results}),
        files=len(matches),
        matches=rank(matches, criteria),
    )


async def run(
    args: argparse.Namespace, queries: list[str], criteria: Criteria, reports: dict[str, QueryReport]
) -> None:
    username, password = read_credentials()
    settings = build_settings(username, password, args.port, not args.no_upnp)

    def on_complete(query: str, results: list[SearchResult]) -> None:
        report = build_report(query, results, criteria)
        reports[query] = report
        print(f"[{len(reports)}/{len(queries)}] {summary_line(report)}", flush=True)

    async with connected_client(settings) as client:
        print(f"Logged in as {username}, searching {len(queries)} queries…", flush=True)
        await search_all(client.searches, queries, args.window, args.concurrency, on_complete)


def write_reports(output: Path, queries: list[str], reports: dict[str, QueryReport]) -> None:
    ordered = [reports[query] for query in queries if query in reports]
    output.parent.mkdir(parents=True, exist_ok=True)
    json_path = output.with_name(f"{output.name}.json")
    csv_path = output.with_name(f"{output.name}.csv")
    write_json(json_path, ordered)
    write_csv(csv_path, ordered)
    print(f"Wrote {len(ordered)} searches to {json_path} and {csv_path}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.ERROR)
    queries = read_queries(args.queries)

    if not queries:
        print("No queries found", file=sys.stderr)
        return 1

    criteria = Criteria(args.formats, args.min_bitrate, args.free_slots_only, args.limit)
    reports: dict[str, QueryReport] = {}

    try:
        asyncio.run(run(args, queries, criteria, reports))
    except AuthenticationError as error:
        print(f"Login failed: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted, saving what we have", file=sys.stderr)
    finally:
        if reports:
            write_reports(args.output, queries, reports)

    return 0
