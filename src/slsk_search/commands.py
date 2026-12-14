import asyncio
import getpass
import json
import logging
import signal
import sys
import time
from argparse import Namespace
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TextIO

from aioslsk.exceptions import AuthenticationError
from aioslsk.search.model import SearchResult

from . import launchd
from .config import Config, initialise_home, load_config, set_username
from .credentials import MissingCredentialsError, resolve_credentials, store_password
from .matches import Criteria, rank, to_matches
from .network import AioslskGateway, build_settings, connected_client, search_all, service_settings
from .queries import read_queries
from .releases import ReleaseListError, parse_release, read_releases
from .report import QueryReport, summary_line, write_csv, write_json
from .service import Service
from .status import build_status, format_status
from .store import Store
from .tui import Watch


def emit(args: Namespace, payload: object, text: str) -> None:
    print(json.dumps(payload, indent=2) if getattr(args, "json", False) else text)


def open_store(config: Config) -> Store:
    config.home.mkdir(parents=True, exist_ok=True)
    return Store(config.database_path)


def init_command(args: Namespace, config: Config) -> int:
    path = initialise_home(config.home)
    emit(args, {"config": str(path)}, f"Config: {path}\nEdit it, then run `slsk login`.")
    return 0


async def verify_login(config: Config, username: str, password: str) -> None:
    settings = build_settings(username, password, config.listen_port, upnp=False)
    async with connected_client(settings):
        pass


def login_command(args: Namespace, config: Config) -> int:
    initialise_home(config.home)
    username = args.username or config.username or input("Soulseek username: ")
    password = getpass.getpass("Soulseek password: ")

    try:
        asyncio.run(verify_login(config, username, password))
    except AuthenticationError as error:
        print(f"Login failed: {error}", file=sys.stderr)
        return 1

    store_password(username, password)
    set_username(config.config_path, username)
    print(f"Logged in as {username}; password saved to the Keychain")
    return 0


def add_command(args: Namespace, config: Config) -> int:
    try:
        specs, invalid = read_releases(args.file)
    except ReleaseListError as error:
        print(error, file=sys.stderr)
        return 2

    store = open_store(config)
    added = store.add(specs, time.time())
    store.log(None, "added", f"{added} releases added ({len(specs) - added} already listed)", time.time())
    emit(
        args,
        {"added": added, "already_listed": len(specs) - added, "invalid": invalid},
        "\n".join(
            [
                f"Added {added} releases ({len(specs) - added} already listed)",
                *(f"  skipped {item}" for item in invalid),
            ]
        ),
    )
    return 0


def list_command(args: Namespace, config: Config) -> int:
    releases = open_store(config).releases(args.status or ())
    payload = [
        {
            "id": release.id,
            "release": release.line,
            "status": release.status,
            "attempts": release.attempts,
            "last_error": release.last_error,
            "year": release.year,
            "label": release.label,
            "catno": release.catno,
        }
        for release in releases
    ]
    text = "\n".join(
        f"[{item['id']}] {item['status']:<11} {item['release']}"
        + (f"  ({item['last_error']})" if item["last_error"] else "")
        for item in payload
    )
    emit(args, payload, text or "No releases")
    return 0


def watch_command(args: Namespace, config: Config) -> int:
    config.home.mkdir(parents=True, exist_ok=True)
    Watch(config.database_path, args.interval).run()
    return 0


def status_command(args: Namespace, config: Config) -> int:
    status = build_status(open_store(config), time.time())
    emit(args, status, format_status(status))
    return 0


def retry_command(args: Namespace, config: Config) -> int:
    store = open_store(config)
    ids = [release.id for release in store.releases(["given_up"])] if args.given_up else args.ids
    count = store.retry(ids, time.time())
    emit(args, {"retried": count}, f"Queued {count} releases for a fresh search")
    return 0


def upgrade_command(args: Namespace, config: Config) -> int:
    store = open_store(config)
    ids = store.partials() if args.partials else args.ids
    count = store.want_upgrades(ids, time.time())
    emit(args, {"upgrading": count}, f"Looking for fuller copies of {count} releases")
    return 0


def skip_command(args: Namespace, config: Config) -> int:
    count = open_store(config).skip(args.ids, time.time())
    emit(args, {"skipped": count}, f"Skipped {count} releases")
    return 0


def configure_service_logging(config: Config, verbose: bool, console: TextIO = sys.stderr) -> None:
    config.logs_dir.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_handler = RotatingFileHandler(config.logs_dir / "service.log", maxBytes=10_000_000, backupCount=5)
    console_handler = logging.StreamHandler(console)
    console_handler.setLevel(logging.INFO if console.isatty() else logging.CRITICAL)

    for handler in (file_handler, console_handler):
        handler.setFormatter(formatter)

    logging.basicConfig(level=logging.INFO, handlers=[file_handler, console_handler], force=True)
    logging.getLogger("aioslsk").setLevel(logging.DEBUG if verbose else logging.ERROR)


async def serve(config: Config, until_done: bool) -> None:
    credentials = resolve_credentials(config.username)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()

    for signum in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signum, stop.set)

    store = open_store(config)
    async with connected_client(service_settings(config, credentials), str(config.home)) as client:
        service = Service(store, AioslskGateway(client), config)
        await service.run(stop, credentials.username, until_done)


def run_command(args: Namespace, config: Config) -> int:
    configure_service_logging(config, args.verbose)

    try:
        asyncio.run(serve(config, args.until_done))
    except (AuthenticationError, MissingCredentialsError) as error:
        logging.getLogger(__name__).error("Login failed: %s", error)
        return 1

    return 0


def build_report(query: str, results: list[SearchResult], criteria: Criteria) -> QueryReport:
    matches = to_matches(results)
    return QueryReport(
        query=query,
        users=len({result.username for result in results}),
        files=len(matches),
        matches=rank(matches, criteria),
    )


def write_reports(output: Path, queries: list[str], reports: dict[str, QueryReport]) -> None:
    ordered = [reports[query] for query in queries if query in reports]
    output.parent.mkdir(parents=True, exist_ok=True)
    json_path = output.with_name(f"{output.name}.json")
    csv_path = output.with_name(f"{output.name}.csv")
    write_json(json_path, ordered)
    write_csv(csv_path, ordered)
    print(f"Wrote {len(ordered)} searches to {json_path} and {csv_path}")


async def search_report(args: Namespace, config: Config, queries: list[str], reports: dict[str, QueryReport]) -> None:
    credentials = resolve_credentials(config.username)
    settings = build_settings(credentials.username, credentials.password, args.port or config.listen_port, config.upnp)
    criteria = Criteria(args.formats or config.formats, args.min_bitrate, args.free_slots_only, args.limit)

    def on_complete(query: str, results: list[SearchResult]) -> None:
        report = build_report(query, results, criteria)
        reports[query] = report
        print(f"[{len(reports)}/{len(queries)}] {summary_line(report)}", flush=True)

    async with connected_client(settings) as client:
        print(f"Logged in as {credentials.username}, searching {len(queries)} queries…", flush=True)
        await search_all(client.searches, queries, args.window, args.concurrency, on_complete)


def search_command(args: Namespace, config: Config) -> int:
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.ERROR)
    queries = read_queries(args.file)

    if not queries:
        print("No queries found", file=sys.stderr)
        return 1

    if args.download:
        open_store(config).add([parse_release(query) for query in queries], time.time())
        return run_command(Namespace(verbose=args.verbose, until_done=True), config)

    reports: dict[str, QueryReport] = {}

    try:
        asyncio.run(search_report(args, config, queries, reports))
    except (AuthenticationError, MissingCredentialsError) as error:
        print(f"Login failed: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted, saving what we have", file=sys.stderr)
    finally:
        if reports:
            write_reports(args.output, queries, reports)

    return 0


def service_command(args: Namespace, config: Config) -> int:
    actions = {
        "install": lambda: {"installed": str(launchd.install(config.home, args.keep_awake))},
        "uninstall": lambda: {"removed": launchd.uninstall()},
        "restart": lambda: {"restarted": launchd.restart()},
        "status": launchd_state,
    }
    result = actions[args.action]()
    emit(args, result, "\n".join(f"{key}: {value}" for key, value in result.items()))
    return 0


def launchd_state() -> dict[str, object]:
    state = launchd.state()
    return {"installed": state.installed, "loaded": state.loaded, "pid": state.pid, "last_exit": state.last_exit}


COMMANDS = {
    "init": init_command,
    "login": login_command,
    "add": add_command,
    "list": list_command,
    "status": status_command,
    "watch": watch_command,
    "retry": retry_command,
    "skip": skip_command,
    "upgrade": upgrade_command,
    "run": run_command,
    "search": search_command,
    "service": service_command,
}


def dispatch(args: Namespace) -> int:
    return COMMANDS[args.command](args, load_config())
