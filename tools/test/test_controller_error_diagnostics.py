import errno
import json
import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tools import pc2_collection_controller as controller
from tools.collection_control_lock import OperationLockBusy, operation_lock
from tools.pc2_collection_controller import unavailable_event


def test_settings_drift_is_distinguishable_without_weakening_the_gate():
    event = json.loads(
        unavailable_event(
            ValueError(
                "Live settings drift from provisioned Compose; refusing to overwrite"
            )
        )
    )
    assert event["reason"] == "settings_drift"
    assert event["operation_replayed"] is False


@pytest.mark.parametrize(
    "error",
    [
        ValueError("secret-token-in-invalid-config"),
        OSError("secret-token-in-url"),
        subprocess.TimeoutExpired(["docker", "secret-token-in-command"], 20),
        subprocess.CalledProcessError(1, ["secret-token-in-command"]),
    ],
)
def test_diagnostics_never_echo_exception_text_or_commands(error):
    output = unavailable_event(error)
    assert "secret-token" not in output
    assert json.loads(output)["operation_replayed"] is False


@pytest.fixture
def fake_flock(tmp_path, monkeypatch):
    if os.name == "posix":
        tmp_path.chmod(0o700)
    monkeypatch.setattr(os, "O_NOFOLLOW", 0, raising=False)
    flock = Mock()
    monkeypatch.setitem(
        sys.modules,
        "fcntl",
        SimpleNamespace(flock=flock, LOCK_EX=1, LOCK_NB=2, LOCK_UN=4),
    )
    return flock


def busy():
    return BlockingIOError(errno.EAGAIN, "secret-token")


def test_only_shared_lock_acquisition_contention_is_expected(tmp_path, fake_flock):
    fake_flock.side_effect = busy()
    with pytest.raises(OperationLockBusy), operation_lock(tmp_path):
        pytest.fail("shared lock was not acquired")
    with (
        pytest.raises(BlockingIOError) as singleton,
        operation_lock(tmp_path, name="controller.lock"),
    ):
        pytest.fail("second controller started")
    assert type(singleton.value) is BlockingIOError
    fake_flock.side_effect = [None, busy()]
    with pytest.raises(BlockingIOError) as unlock, operation_lock(tmp_path):
        pass
    assert type(unlock.value) is BlockingIOError
    fake_flock.side_effect = PermissionError("secret-token")
    with pytest.raises(PermissionError), operation_lock(tmp_path):
        pytest.fail("permission error ignored")


def test_controller_summarizes_wait_but_reports_io_errors_immediately(
    tmp_path, monkeypatch, fake_flock, capsys
):
    # Singleton, 13 busy ticks, one failing business step, a new wait, then success.
    fake_flock.side_effect = [
        None,
        *[busy() for _ in range(13)],
        None,
        None,
        busy(),
        None,
        None,
        None,
    ]
    now = 0

    def tick(seconds):
        nonlocal now
        assert seconds == 5
        now += seconds
        if now == 80:
            raise SystemExit

    monkeypatch.setattr(
        controller, "time", SimpleNamespace(monotonic=lambda: now, sleep=tick)
    )
    settings = SimpleNamespace(
        journal=tmp_path / "settings", step=Mock(side_effect=[busy(), None])
    )
    restart = SimpleNamespace(journal=tmp_path / "restart", step=Mock())
    cache = Mock()
    with pytest.raises(SystemExit):
        controller.run_loop(tmp_path, cache, settings, restart, None, None, None)
    assert cache.clear.call_count == 16
    assert settings.step.call_count == 2
    restart.step.assert_called_once_with()
    lines = capsys.readouterr().out
    assert "secret-token" not in lines
    events = [json.loads(line) for line in lines.splitlines()]
    assert all(event["operation_replayed"] is False for event in events)
    assert [
        (e["event"], e.get("skipped_polls"), e.get("wait_seconds")) for e in events
    ] == [
        ("collection_controller_lock_busy", 1, 0),
        ("collection_controller_lock_busy", 13, 60),
        ("collection_controller_lock_acquired", 13, 65),
        ("collection_controller_unavailable", None, None),
        ("collection_controller_lock_busy", 1, 0),
        ("collection_controller_lock_acquired", 1, 5),
    ]
    assert events[3]["reason"] == "transport_or_filesystem_unavailable"
    assert events[3]["error_type"] == "BlockingIOError"
