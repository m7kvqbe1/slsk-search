import math
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import ClassVar

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.coordinate import Coordinate
from textual.widgets import DataTable, Footer, Header, Label, ProgressBar, Static, TabbedContent, TabPane

from .dashboard import snapshot
from .status import human_bytes
from .store import Store

Row = tuple[str, tuple[object, ...]]

COLUMNS = {
    "active": ("Release", "From", "Files", "Progress", "Size", "State", "Idle"),
    "problems": ("Release", "Status", "Searches", "Next search", "Last problem"),
    "recent": ("Release", "Finished"),
    "refusals": ("Reason", "Refusals", "Users"),
    "events": ("When", "Event", "Detail"),
}
TABS = {
    "problems": "Needs attention",
    "recent": "Recently finished",
    "refusals": "Refused by peers",
    "events": "Activity",
}
LEVELS = "▁▂▃▄▅▆▇█"
STATUS_STYLES = {"given_up": "red", "waiting": "yellow", "downloading": "green", "queued": "dim"}


def seconds_since(value: str, now: float) -> float:
    return now - datetime.fromisoformat(value).timestamp()


def ago(value: str | None, now: float) -> str:
    if not value:
        return "never"

    seconds = seconds_since(value, now)

    if seconds < 60:
        return "just now"

    if seconds < 3600:
        return f"{round(seconds / 60)} min ago"

    if seconds < 2 * 86_400:
        return f"{round(seconds / 3600)} h ago"

    return datetime.fromisoformat(value).astimezone().strftime("%-d %b, %H:%M")


def until(value: str | None, now: float) -> str:
    if not value:
        return "—"

    minutes = round(-seconds_since(value, now) / 60)

    if minutes <= 0:
        return "due now"

    return f"in {minutes} min" if minutes < 90 else f"in {round(minutes / 60)} h"


def bar(percent: int, width: int = 10) -> str:
    filled = min(width, percent * width // 100)
    return "█" * filled + "░" * (width - filled)


def daily_line(daily: list[dict[str, object]]) -> str:
    counts = [int(row["completed"]) for row in daily]
    top = max(counts, default=0)
    bars = " ".join(LEVELS[math.ceil(count / top * len(LEVELS)) - 1] if count else "·" for count in counts)
    return f"{bars}  {sum(counts)} in {len(counts)} days, {counts[-1] if counts else 0} today"


def service_line(totals: dict[str, object], now: float) -> Text:
    running = totals["service"] == "running"
    details = (
        f"running as {totals['username']} · {human_bytes(totals['speed_kb_s'] * 1024)}/s · "
        f"heard from {ago(totals['heartbeat_at'], now)}"
        if running
        else f"stopped · last heard {ago(totals['heartbeat_at'], now)}"
    )
    return Text.assemble(("● ", "green" if running else "red"), details)


def totals_line(totals: dict[str, object]) -> str:
    wanted = totals["releases"] - totals["skipped"]
    return (
        f"{totals['done']}/{wanted} done · {totals['downloading']} downloading · {totals['queued']} queued · "
        f"{totals['waiting_retry']} waiting to retry · {totals['given_up']} given up · "
        f"{totals['downloaded_gb']} GB received"
    )


def styled(value: str) -> Text:
    return Text(value.replace("_", " "), style=STATUS_STYLES.get(value, ""))


def table_rows(data: dict[str, object], now: float) -> dict[str, list[Row]]:
    return {
        "active": [
            (
                str(item["id"]),
                (
                    item["release"],
                    item["username"],
                    item["files"],
                    f"{bar(item['percent'])} {item['percent']:>3}%",
                    f"{item['size_mb']:,.1f} MB",
                    styled(item["state"]),
                    f"{item['idle_minutes']} min",
                ),
            )
            for item in data["active"]
        ],
        "problems": [
            (
                str(item["id"]),
                (
                    item["release"],
                    styled(item["status"]),
                    item["attempts"],
                    until(item["next_attempt_at"], now),
                    item["last_error"] or "",
                ),
            )
            for item in data["problems"]
        ],
        "recent": [(str(item["id"]), (item["release"], ago(item["completed_at"], now))) for item in data["recent"]],
        "refusals": [(item["reason"], (item["reason"], item["count"], item["users"])) for item in data["refusals"]],
        "events": [
            (f"{index}:{item['at']}", (ago(item["at"], now), item["kind"], item["message"]))
            for index, item in enumerate(data["events"])
        ],
    }


def fill(table: DataTable, rows: list[Row]) -> None:
    cursor = table.cursor_coordinate
    scroll = table.scroll_y
    table.clear()

    for key, cells in rows:
        table.add_row(*cells, key=key)

    if table.row_count:
        table.cursor_coordinate = Coordinate(min(cursor.row, table.row_count - 1), cursor.column)

    table.scroll_to(y=scroll, animate=False)


class Watch(App):
    TITLE = "Soulseek downloads"
    BINDINGS: ClassVar = [
        Binding("q", "quit", "Quit"),
        Binding("r", "refresh_now", "Refresh"),
        *(
            Binding(str(number), f"show_tab('{name}-tab')", title)
            for number, (name, title) in enumerate(TABS.items(), 1)
        ),
    ]
    CSS = """
    #summary { height: auto; padding: 1 2 0 2; }
    #service, #totals { height: 1; }
    #progress-row, #daily-row { height: 1; padding: 0 2; margin-top: 1; }
    #progress-row Label, #daily-row Label { width: 18; color: $text-muted; }
    #daily { width: 1fr; }
    .heading { padding: 1 2 0 2; text-style: bold; }
    #active { height: auto; max-height: 12; margin: 0 2; }
    TabbedContent { height: 1fr; margin: 1 1 0 1; }
    """

    def __init__(self, database: Path, interval: float = 2.0, clock: Callable[[], float] = time.time):
        super().__init__()
        self.store = Store(database)
        self.interval = interval
        self.clock = clock
        self.shown: dict[str, list[Row]] = {}

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="summary"):
            yield Static(id="service")
            yield Static(id="totals")
        with Horizontal(id="progress-row"):
            yield Label("Wanted list")
            yield ProgressBar(id="progress", show_eta=False)
        with Horizontal(id="daily-row"):
            yield Label("Finished per day")
            yield Static(id="daily")
        yield Static("Downloading now", classes="heading")
        yield DataTable(id="active", cursor_type="none", zebra_stripes=True)
        with TabbedContent():
            for name, title in TABS.items():
                with TabPane(title, id=f"{name}-tab"):
                    yield DataTable(id=name, cursor_type="row", zebra_stripes=True)
        yield Footer()

    def on_mount(self) -> None:
        for name, columns in COLUMNS.items():
            self.query_one(f"#{name}", DataTable).add_columns(*columns)

        self.refresh_data()
        self.set_interval(self.interval, self.refresh_data)

    def action_refresh_now(self) -> None:
        self.refresh_data()

    def action_show_tab(self, tab: str) -> None:
        self.query_one(TabbedContent).active = tab
        self.query_one(f"#{tab.removesuffix('-tab')}", DataTable).focus()

    def refresh_data(self) -> None:
        now = self.clock()
        data = snapshot(self.store, now)
        totals = data["totals"][0]
        self.query_one("#service", Static).update(service_line(totals, now))
        self.query_one("#totals", Static).update(totals_line(totals))
        self.query_one(ProgressBar).update(
            total=max(1, totals["releases"] - totals["skipped"]), progress=totals["done"]
        )
        self.query_one("#daily", Static).update(daily_line(data["daily"]))

        for name, rows in table_rows(data, now).items():
            if self.shown.get(name) != rows:
                fill(self.query_one(f"#{name}", DataTable), rows)
                self.shown[name] = rows

        tabs = self.query_one(TabbedContent)

        for name, title in TABS.items():
            tabs.get_tab(f"{name}-tab").label = f"{title} ({len(data[name])})"
