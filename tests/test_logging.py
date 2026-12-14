import io
import logging

import pytest

from slsk_search.commands import configure_service_logging
from slsk_search.config import Config


class Console(io.StringIO):
    def __init__(self, interactive):
        super().__init__()
        self.interactive = interactive

    def isatty(self):
        return self.interactive


@pytest.fixture(autouse=True)
def restore_logging():
    root = logging.getLogger()
    saved = (root.handlers[:], root.level, logging.getLogger("aioslsk").level)
    yield
    root.handlers[:], root.level = saved[0], saved[1]
    logging.getLogger("aioslsk").setLevel(saved[2])


def emit_samples():
    logging.getLogger("aioslsk.network").warning("failed to fulfill ConnectToPeer request")
    logging.getLogger("aioslsk.network").error("listening port gone")
    logging.getLogger("slsk_search.service").info("searched: A - One")
    logging.getLogger("slsk_search.service").critical("service stopped")


@pytest.mark.parametrize(
    ("interactive", "console_lines"),
    [
        (False, ["service stopped"]),
        (True, ["listening port gone", "searched: A - One", "service stopped"]),
    ],
)
def test_service_logging_keeps_peer_noise_out(tmp_path, interactive, console_lines):
    console = Console(interactive)
    configure_service_logging(Config(home=tmp_path), verbose=False, console=console)

    emit_samples()

    log = (tmp_path / "logs" / "service.log").read_text()
    assert "ConnectToPeer" not in log
    assert "listening port gone" in log
    assert "searched: A - One" in log
    assert [line.split(": ", 1)[1] for line in console.getvalue().splitlines()] == console_lines
