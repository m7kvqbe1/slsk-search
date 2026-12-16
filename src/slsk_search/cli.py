import argparse
from pathlib import Path

from .commands import dispatch
from .store import STATUSES


def parse_formats(value: str) -> tuple[str, ...]:
    return tuple(part.strip().lstrip(".").lower() for part in value.split(",") if part.strip())


def add_json_flag(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="machine-readable output")


def add_search_parser(commands: argparse._SubParsersAction) -> None:
    parser = commands.add_parser("search", help="one-off search of a list, written to JSON and CSV")
    parser.add_argument("file", type=Path, help="file with one search per line, or - for stdin")
    parser.add_argument("-o", "--output", type=Path, default=Path("results"), help="output prefix (default: results)")
    parser.add_argument("--window", type=float, default=15, help="seconds to collect results per search")
    parser.add_argument("--concurrency", type=int, default=3, help="searches in flight at once")
    parser.add_argument("--limit", type=int, default=10, help="matches kept per search")
    parser.add_argument("--formats", type=parse_formats, default=(), help="extensions in preference order")
    parser.add_argument("--min-bitrate", type=int, default=0, help="drop files reporting a lower bitrate")
    parser.add_argument("--free-slots-only", action="store_true", help="only users with a free upload slot")
    parser.add_argument("--port", type=int, default=0, help="listening port (default: from config)")
    parser.add_argument("--download", action="store_true", help="add each line as a release and download them all")
    parser.add_argument("-v", "--verbose", action="store_true", help="show aioslsk debug logging")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="slsk", description="Find and download releases from Soulseek over time.")
    commands = parser.add_subparsers(dest="command", required=True)

    add_json_flag(commands.add_parser("init", help="create the home directory and config"))

    login = commands.add_parser("login", help="check credentials and save the password to the Keychain")
    login.add_argument("username", nargs="?", help="Soulseek username (default: from config)")

    add = commands.add_parser(
        "add", help="add releases (a JSON list or one 'Artist - Title' per line) to the wanted list"
    )
    add.add_argument("file", type=Path, help="file of releases, or - for stdin")
    add_json_flag(add)

    listing = commands.add_parser("list", help="list releases on the wanted list")
    listing.add_argument("--status", action="append", choices=STATUSES, help="filter by status (repeatable)")
    add_json_flag(listing)

    add_json_flag(commands.add_parser("status", help="progress summary"))

    retry = commands.add_parser("retry", help="search again for releases that are waiting, given up or skipped")
    retry.add_argument("ids", nargs="*", type=int, help="release ids")
    retry.add_argument("--given-up", action="store_true", help="retry every given-up release")
    add_json_flag(retry)

    skip = commands.add_parser("skip", help="stop looking for releases")
    skip.add_argument("ids", nargs="+", type=int, help="release ids")
    add_json_flag(skip)

    upgrade = commands.add_parser("upgrade", help="look for a fuller copy of finished releases")
    upgrade.add_argument("ids", nargs="*", type=int, help="release ids")
    upgrade.add_argument("--partials", action="store_true", help="every release that came in partial")
    add_json_flag(upgrade)

    run = commands.add_parser("run", help="run the search and download service in the foreground")
    run.add_argument("--until-done", action="store_true", help="exit once nothing is due or in flight")
    run.add_argument("-v", "--verbose", action="store_true", help="show aioslsk debug logging")

    service = commands.add_parser("service", help="manage the launchd agent that keeps `slsk run` going")
    service.add_argument("action", choices=("install", "uninstall", "restart", "status"))
    service.add_argument(
        "--keep-awake", action="store_true", help="stop the Mac idle-sleeping while running, on battery too"
    )
    add_json_flag(service)

    watch = commands.add_parser("watch", help="live dashboard in the terminal (q quits)")
    watch.add_argument("--interval", type=float, default=2.0, help="seconds between refreshes (default: 2)")

    add_search_parser(commands)
    return parser


def main(argv: list[str] | None = None) -> int:
    return dispatch(build_parser().parse_args(argv))
