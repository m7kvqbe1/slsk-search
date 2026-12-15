import os
import plistlib
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

LABEL = "local.slsk-search"
DEFAULT_AGENTS_DIR = Path("~/Library/LaunchAgents").expanduser()

Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]


@dataclass(frozen=True, slots=True)
class AgentState:
    installed: bool
    loaded: bool
    pid: int | None
    last_exit: str | None


def launchctl(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["launchctl", *arguments], capture_output=True, text=True, check=False)


def domain() -> str:
    return f"gui/{os.getuid()}"


def service_target() -> str:
    return f"{domain()}/{LABEL}"


def plist_path(agents_dir: Path) -> Path:
    return agents_dir / f"{LABEL}.plist"


def slsk_executable() -> str:
    return str(Path(sys.executable).parent / "slsk")


def build_plist(executable: str, home: Path, keep_awake: bool) -> dict[str, object]:
    command = [executable, "run"]
    return {
        "Label": LABEL,
        "ProgramArguments": ["/usr/bin/caffeinate", "-i", "-s", *command] if keep_awake else command,
        "EnvironmentVariables": {"SLSK_HOME": str(home)},
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 60,
        "ProcessType": "Standard",
        "StandardOutPath": str(home / "logs" / "launchd.log"),
        "StandardErrorPath": str(home / "logs" / "launchd.log"),
    }


def install(home: Path, keep_awake: bool, agents_dir: Path = DEFAULT_AGENTS_DIR, runner: Runner = launchctl) -> Path:
    path = plist_path(agents_dir)
    agents_dir.mkdir(parents=True, exist_ok=True)
    (home / "logs").mkdir(parents=True, exist_ok=True)
    runner(["bootout", service_target()])

    with path.open("wb") as handle:
        plistlib.dump(build_plist(slsk_executable(), home, keep_awake), handle)

    result = runner(["bootstrap", domain(), str(path)])

    if result.returncode != 0:
        raise RuntimeError(f"launchctl bootstrap failed: {result.stderr.strip()}")

    return path


def uninstall(agents_dir: Path = DEFAULT_AGENTS_DIR, runner: Runner = launchctl) -> bool:
    path = plist_path(agents_dir)
    runner(["bootout", service_target()])
    existed = path.exists()
    path.unlink(missing_ok=True)
    return existed


def restart(runner: Runner = launchctl) -> bool:
    return runner(["kickstart", "-k", service_target()]).returncode == 0


def parse_field(output: str, name: str) -> str | None:
    match = re.search(rf"^\s*{re.escape(name)} = (.+)$", output, re.MULTILINE)
    return match.group(1).strip() if match else None


def state(agents_dir: Path = DEFAULT_AGENTS_DIR, runner: Runner = launchctl) -> AgentState:
    result = runner(["print", service_target()])
    loaded = result.returncode == 0
    pid = parse_field(result.stdout, "pid") if loaded else None
    return AgentState(
        installed=plist_path(agents_dir).exists(),
        loaded=loaded,
        pid=int(pid) if pid and pid.isdigit() else None,
        last_exit=parse_field(result.stdout, "last exit code") if loaded else None,
    )
