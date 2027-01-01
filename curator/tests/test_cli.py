"""How a command ends when it is asked to stop."""

import os
import signal
import sys

import pytest

from curator import cli


def test_a_command_systemd_stops_does_not_count_as_finished(monkeypatch):
    def stopped_midway(arguments) -> int:
        os.kill(os.getpid(), signal.SIGTERM)
        return 0

    before = signal.getsignal(signal.SIGTERM)
    monkeypatch.setattr(cli, "run_status", stopped_midway)
    monkeypatch.setattr(sys, "argv", ["curator", "status"])
    try:
        with pytest.raises(SystemExit) as ended:
            cli.entry()
    finally:
        signal.signal(signal.SIGTERM, before)
    assert ended.value.code == cli.INTERRUPTED
