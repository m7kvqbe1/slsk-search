import os
import re
import tomllib
from dataclasses import dataclass, fields, replace
from pathlib import Path

DEFAULT_HOME = "~/.slsk-search"
DEFAULT_DOWNLOADS_DIR = Path("~/Music/Soulseek").expanduser()

CONFIG_TEMPLATE = """\
# Soulseek username. The password lives in the macOS Keychain (run `slsk login`).
username = ""

# Where finished releases go, one folder per release.
downloads_dir = "~/Music/Soulseek"

# Folders shared back to the network. Many users refuse uploads to people who share nothing.
shared_dirs = []

# Allowed formats in preference order, e.g. ["flac", "mp3"]. Empty means any audio format.
formats = []

# Skip folders whose average reported bitrate is below this (0 disables the check).
min_bitrate = 0

listen_port = 60000
upnp = true

# Seconds to collect results per search, and seconds between searches.
search_window = 20
search_interval = 30

# Releases in flight at once, waiting in a user's upload queue or downloading (never more than one per user).
max_active_releases = 20

# Seconds to wait for a source to send its first bytes before trying the next one.
start_timeout = 1200

# Seconds to wait once a source has put the request in its upload queue, before trying the next one.
queued_timeout = 21600

# Seconds without 1 MB of progress, once a source has started sending, before trying the next one.
stall_timeout = 3600

# Seconds to wait before searching again for a release with no usable source, per attempt.
retry_backoff = [3600, 14400, 43200, 86400]

# Searches per release before it is marked given_up; 0 keeps searching for ever.
max_attempts = 0

# Candidate folders kept per search.
max_candidates = 10
"""


@dataclass(frozen=True, slots=True)
class Config:
    home: Path
    username: str = ""
    downloads_dir: Path = DEFAULT_DOWNLOADS_DIR
    shared_dirs: tuple[Path, ...] = ()
    formats: tuple[str, ...] = ()
    min_bitrate: int = 0
    listen_port: int = 60000
    upnp: bool = True
    search_window: float = 20
    search_interval: float = 30
    max_active_releases: int = 20
    start_timeout: float = 1200
    queued_timeout: float = 21600
    stall_timeout: float = 3600
    retry_backoff: tuple[int, ...] = (3600, 14400, 43200, 86400)
    max_attempts: int = 0
    max_candidates: int = 10

    @property
    def config_path(self) -> Path:
        return self.home / "config.toml"

    @property
    def database_path(self) -> Path:
        return self.home / "state.db"

    @property
    def logs_dir(self) -> Path:
        return self.home / "logs"

    @property
    def unrequested_dir(self) -> Path:
        return self.home / "unrequested"

    @property
    def replaced_dir(self) -> Path:
        return self.downloads_dir.with_name(f"{self.downloads_dir.name}-replaced")


CONVERTERS = {
    "downloads_dir": lambda value: Path(value).expanduser(),
    "shared_dirs": lambda value: tuple(Path(item).expanduser() for item in value),
    "formats": lambda value: tuple(item.lstrip(".").lower() for item in value),
    "retry_backoff": tuple,
}

CONFIGURABLE = frozenset(field.name for field in fields(Config)) - {"home"}


def home_dir() -> Path:
    return Path(os.environ.get("SLSK_HOME", DEFAULT_HOME)).expanduser()


def convert(key: str, value: object) -> object:
    return CONVERTERS.get(key, lambda item: item)(value)


def parse_config(home: Path, text: str) -> Config:
    raw = tomllib.loads(text)
    unknown = sorted(set(raw) - CONFIGURABLE)

    if unknown:
        raise ValueError(f"Unknown config keys: {', '.join(unknown)}")

    return replace(Config(home=home), **{key: convert(key, value) for key, value in raw.items()})


def load_config(home: Path | None = None) -> Config:
    resolved = home or home_dir()
    path = resolved / "config.toml"
    return parse_config(resolved, path.read_text(encoding="utf-8")) if path.exists() else Config(home=resolved)


def initialise_home(home: Path) -> Path:
    (home / "logs").mkdir(parents=True, exist_ok=True)
    path = home / "config.toml"

    if not path.exists():
        path.write_text(CONFIG_TEMPLATE, encoding="utf-8")

    return path


USERNAME_LINE = re.compile(r"(?m)^username\s*=.*$")


def set_username(path: Path, username: str) -> None:
    text = path.read_text(encoding="utf-8") if path.exists() else CONFIG_TEMPLATE
    line = f"username = {toml_string(username)}"
    updated = USERNAME_LINE.sub(lambda _: line, text, count=1) if USERNAME_LINE.search(text) else f"{line}\n{text}"
    path.write_text(updated, encoding="utf-8")


def toml_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
