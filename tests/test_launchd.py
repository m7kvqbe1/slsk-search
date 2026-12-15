import plistlib
import subprocess

import pytest

from slsk_search import launchd


class FakeLaunchctl:
    def __init__(self, outputs=None):
        self.calls = []
        self.outputs = outputs or {}

    def __call__(self, arguments):
        self.calls.append(arguments[0])
        returncode, stdout = self.outputs.get(arguments[0], (0, ""))
        return subprocess.CompletedProcess(arguments, returncode, stdout, "boom")


@pytest.mark.parametrize(
    ("keep_awake", "program"),
    [(False, ["/venv/slsk", "run"]), (True, ["/usr/bin/caffeinate", "-i", "-s", "/venv/slsk", "run"])],
)
def test_build_plist(tmp_path, keep_awake, program):
    plist = launchd.build_plist("/venv/slsk", tmp_path, keep_awake)

    assert plist["ProgramArguments"] == program
    assert plist["EnvironmentVariables"] == {"SLSK_HOME": str(tmp_path)}
    assert plist["KeepAlive"] is True
    assert plist["StandardOutPath"] == str(tmp_path / "logs" / "launchd.log")


def test_build_plist_runs_at_standard_priority_so_battery_power_does_not_starve_it(tmp_path):
    plist = launchd.build_plist("/venv/slsk", tmp_path, keep_awake=True)

    assert plist["ProcessType"] == "Standard"


def test_install_replaces_any_loaded_agent_and_bootstraps(tmp_path):
    runner = FakeLaunchctl()

    path = launchd.install(tmp_path / "home", False, agents_dir=tmp_path / "agents", runner=runner)

    assert runner.calls == ["bootout", "bootstrap"]
    assert plistlib.loads(path.read_bytes())["Label"] == launchd.LABEL
    assert (tmp_path / "home" / "logs").is_dir()


def test_install_raises_when_bootstrap_fails(tmp_path):
    runner = FakeLaunchctl({"bootstrap": (5, "")})

    with pytest.raises(RuntimeError, match="boom"):
        launchd.install(tmp_path, False, agents_dir=tmp_path, runner=runner)


def test_uninstall_removes_plist(tmp_path):
    launchd.install(tmp_path, False, agents_dir=tmp_path, runner=FakeLaunchctl())

    assert launchd.uninstall(agents_dir=tmp_path, runner=FakeLaunchctl()) is True
    assert launchd.uninstall(agents_dir=tmp_path, runner=FakeLaunchctl()) is False


def test_state_parses_launchctl_print(tmp_path):
    output = "local.slsk-search = {\n\tstate = running\n\tpid = 4242\n\tlast exit code = 0\n}"

    state = launchd.state(agents_dir=tmp_path, runner=FakeLaunchctl({"print": (0, output)}))

    assert state == launchd.AgentState(installed=False, loaded=True, pid=4242, last_exit="0")


def test_state_when_not_loaded(tmp_path):
    state = launchd.state(agents_dir=tmp_path, runner=FakeLaunchctl({"print": (113, "")}))

    assert state == launchd.AgentState(installed=False, loaded=False, pid=None, last_exit=None)
