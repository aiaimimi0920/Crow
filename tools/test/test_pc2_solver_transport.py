"""Native PC2 status and heartbeat boundaries without starting a solver."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from tools import pc2_solver_transport as transport

_IMPORT_MODULES = (
    "tools.pc2_solver_config",
    "tools.pc2_solver_transport",
    "tools.pc2_solver_manual_handoff",
    "tools.pc2_solver_auth",
    "tools.pc2_solver_scope_policy",
    "tools.pc2_solver_scope",
    "tools.pc2_solver_state_store",
    "tools.pc2_solver_retry_state",
    "tools.pc2_solver_fallback",
    "tools.pc2_solver_auth_pending",
    "tools.pc2_solver_cdp",
    "tools.pc2_solver_execution",
    "tools.pc2_solver_loop_control",
    "tools.pc2_solver_loop_probe",
    "tools.pc2_solver_loop_failure",
    "tools.pc2_solver_loop",
    "tools.pc2_solver_maintenance",
    "tools.pc2_solver_target_recovery",
)


@pytest.fixture(scope="module")
def transport_import_results(tmp_path_factory):
    root = tmp_path_factory.mktemp("pc2-import-probes")

    def probe(module_name):
        directory = root / module_name
        directory.mkdir()
        return _probe_transport_import(module_name, directory)

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(_IMPORT_MODULES, pool.map(probe, _IMPORT_MODULES), strict=True))


@pytest.mark.parametrize("module_name", _IMPORT_MODULES)
def test_transport_import_does_not_initialize_solver(
    module_name, transport_import_results
):
    result = transport_import_results[module_name]
    assert result.returncode == 0, result.stdout + result.stderr


def _probe_transport_import(module_name, tmp_path):
    # The child intentionally runs outside the checkout, so pytest's sys.path
    # is not inherited. Preserve an isolated candidate's existing /app fallback.
    roots = [str(Path(__file__).resolve().parents[2]), os.environ.get("PYTHONPATH", "")]
    return subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import importlib, sys; "
                f"importlib.import_module({module_name!r}); "
                "forbidden = {'tools.pc2_solver_context', 'tools.pc2_local_solver', "
                "'src.captcha_solver', 'src.server_context', 'src.storage'}; "
                f"forbidden |= {{'requests', 'tools.internal_api_http'}} if {module_name!r} not in "
                "{'tools.pc2_solver_scope', 'tools.pc2_solver_auth', "
                "'tools.pc2_solver_fallback', 'tools.pc2_solver_auth_pending', "
                "'tools.pc2_solver_cdp', 'tools.pc2_solver_execution', "
                "'tools.pc2_solver_maintenance', 'tools.pc2_solver_target_recovery', "
                "'tools.pc2_solver_loop_control', 'tools.pc2_solver_loop_probe', "
                "'tools.pc2_solver_loop_failure', 'tools.pc2_solver_loop'} else set(); "
                "loaded = forbidden.intersection(sys.modules); "
                "assert not loaded, loaded"
            ),
        ],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, roots))},
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


def test_solver_heartbeat_is_written_atomically(monkeypatch, tmp_path):
    from tools import pc2_local_solver

    heartbeat_path = tmp_path / "solver-heartbeat.json"
    monkeypatch.setattr(transport, "SOLVER_HEARTBEAT_PATH", heartbeat_path)
    monkeypatch.setattr(transport.time, "time", lambda: 1234.5)

    assert pc2_local_solver.write_solver_heartbeat(
        "solver_attempt", challenge_id="captcha-1", attempt=3
    )
    assert json.loads(heartbeat_path.read_text(encoding="utf-8")) == {
        "pid": transport.os.getpid(),
        "updated_at_epoch": 1234.5,
        "phase": "solver_attempt",
        "challenge_id": "captcha-1",
        "attempt": 3,
    }
    assert list(tmp_path.glob("*.tmp")) == []


def test_failed_heartbeat_publication_keeps_previous_watchdog_receipt(
    monkeypatch, tmp_path
):
    path = tmp_path / "solver-heartbeat.json"
    monkeypatch.setattr(transport, "SOLVER_HEARTBEAT_PATH", path)
    assert transport.write_solver_heartbeat("polling")
    previous = path.read_bytes()
    events = []

    def reject_publication(*_args):
        raise OSError("publication failed")

    monkeypatch.setattr(transport.os, "replace", reject_publication)
    monkeypatch.setattr(transport, "log_event", events.append)

    assert not transport.write_solver_heartbeat("solver_attempt")
    assert path.read_bytes() == previous
    assert list(tmp_path.glob("*.tmp")) == []
    assert events[0]["kind"] == "local_solver_heartbeat_write_error"


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (
            {
                "captcha_solver": {
                    "running": True,
                    "paused": False,
                    "manual_required": False,
                }
            },
            {"running": True, "paused": False, "manual_required": False},
        ),
        ([], {"error": "non_dict_status_response"}),
        ({}, {"error": "invalid_captcha_solver_status"}),
        ({"captcha_solver": {}}, {"error": "invalid_captcha_solver_status"}),
        ({"captcha_solver": None}, {"error": "invalid_captcha_solver_status"}),
        (
            {"captcha_solver": {"running": False}},
            {"error": "invalid_captcha_solver_status"},
        ),
        (
            {
                "captcha_solver": {
                    "running": 0,
                    "paused": False,
                    "manual_required": False,
                }
            },
            {"error": "invalid_captcha_solver_status"},
        ),
        (
            {
                "captcha_solver": {
                    "running": False,
                    "paused": "false",
                    "manual_required": False,
                }
            },
            {"error": "invalid_captcha_solver_status"},
        ),
    ],
)
def test_status_entrypoint_uses_native_transport_without_starting_solver(
    monkeypatch, payload, expected
):
    from tools import pc2_local_solver

    requests = []

    def fetch(url, *, timeout):
        requests.append((url, timeout))
        return payload

    from tools import internal_api_http

    monkeypatch.setattr(internal_api_http, "fetch_json", fetch)
    result = pc2_local_solver.read_solver_status("https://crow.example/api/")

    assert requests == [("https://crow.example/api/status", 10)]
    assert result == expected
