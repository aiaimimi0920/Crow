"""Exercise the real PC1 PowerShell/stdio/TLS boundary without opening a browser."""

import hashlib
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from tools import taobao_inplace_auth_handoff as handoff
from tools.pc1_desktop_recovery import RecoveryError
from tools.pc1_recovery_request import execute
from tools.test import test_collection_control_https as tls_fixtures

control = tls_fixtures.control
ROOT = Path(__file__).resolve().parents[2]
WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="PowerShell watcher")


def run_process(arguments, root, *, payload=None, extra_env=None):
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("FAPAI_")
    }
    env["FAPAI_DESKTOP_PYTHON_PATH"] = sys.executable
    env.update(extra_env or {})
    return subprocess.run(
        arguments,
        input=None if payload is None else json.dumps(payload),
        text=True,
        capture_output=True,
        cwd=root,
        env=env,
        timeout=35,
        check=False,
    )


def bridge(payload, root):
    return run_process(
        [sys.executable, "-I", str(ROOT / "tools/pc1_recovery_request.py")],
        root,
        payload=payload,
    )


def request_config(control):
    origin, ca, _, root = control
    token = root / "pc1 recovery.token"
    token.write_text("synthetic-pc1-token-" + "r" * 32, encoding="utf-8")
    return {
        "api_base": origin,
        "ca_file": str(ca),
        "data_root": str(root),
        "token_path": str(token),
        "action": "status",
    }


@pytest.mark.parametrize(
    "overrides",
    [
        {"api_base": "http://198.51.100.42:8001"},
        {"api_base": ""},
        {"action": "../../other"},
        {"action": "claim", "body": []},
        {"action": "status", "body": {"side_effect": True}},
        {"headers": {"X-Fapai-Recovery-Token": "untrusted"}},
    ],
)
def test_invalid_request_is_rejected_before_reading_credentials(monkeypatch, overrides):
    monkeypatch.setattr(
        Path, "read_text", lambda *_, **__: pytest.fail("credential read")
    )
    with pytest.raises(RecoveryError):
        execute(
            {
                "api_base": "https://crow.example",
                "action": "status",
                "data_root": ".",
                **overrides,
            }
        )


def test_stdio_bridge_preserves_metadata_and_reloads_rotated_token(
    control, monkeypatch
):
    payload = request_config(control)
    received = []

    def dispatch(_root, method, path, headers, body):
        received.append((method, path, headers.get("X-Fapai-Recovery-Token"), body))
        return {"ready": True} if path == "/api/status" else {"ok": True}

    monkeypatch.setattr("tools.collection_control_https.dispatch", dispatch)
    root = Path(payload["data_root"])
    token = Path(payload["token_path"])
    first_token = token.read_text(encoding="utf-8")
    assert bridge(payload, root).returncode == 0
    token.write_text("rotated-pc1-fixture-" + "s" * 32, encoding="utf-8")
    body = {"recovery_id": "fixture", "sha256": "a" * 64, "cookie_count": 2}
    result = bridge({**payload, "action": "snapshot_ready", "body": body}, root)
    assert result.returncode == 0, result.stderr
    status = bridge({**payload, "action": "public_status"}, root)
    assert status.returncode == 0 and json.loads(status.stdout) == {"ready": True}
    assert received == [
        ("GET", "/api/collection/auth/recovery", first_token, {}),
        (
            "POST",
            "/api/collection/auth/recovery/snapshot_ready",
            token.read_text(encoding="utf-8"),
            body,
        ),
        ("GET", "/api/status", token.read_text(encoding="utf-8"), {}),
    ]
    assert first_token not in result.stdout + result.stderr


def test_stdio_bridge_rejects_untrusted_tls_and_redirects(control, monkeypatch):
    payload = request_config(control)
    root = Path(payload["data_root"])
    received = []

    def redirect(handler):
        received.append(handler.path)
        handler.send_response(302)
        handler.send_header("Location", payload["api_base"] + "/api/leaked")
        handler.send_header("Content-Length", "0")
        handler.end_headers()

    monkeypatch.setattr("tools.collection_control_https.Handler.do_GET", redirect)
    result = bridge({**payload, "ca_file": ""}, root)
    assert (
        result.returncode == 1
        and json.loads(result.stdout)["code"] == "api_unavailable"
    )
    assert received == []
    result = bridge(payload, root)
    assert (
        result.returncode == 1
        and json.loads(result.stdout)["code"] == "redirect_refused"
    )
    assert received == ["/api/collection/auth/recovery"]


@WINDOWS
@pytest.mark.parametrize(
    "recovery, outcome",
    [
        ({"active": None}, "automatic_auth_not_allowed"),
        *[
            (
                {"automatic_auth_allowed": value, "active": None},
                "automatic_auth_not_allowed",
            )
            for value in ("true", 1, [False, True])
        ],
        ({"automatic_auth_allowed": True, "active": None}, "idle"),
        (
            {
                "automatic_auth_allowed": True,
                "active": {"manual_request_id": "desktop"},
            },
            "desktop_owned",
        ),
        (
            {
                "automatic_auth_allowed": True,
                "active": {"recovery_id": "done", "status": "succeeded"},
            },
            "no_pc1_work",
        ),
    ],
)
def test_watcher_tls_roundtrip_exits_without_opening_auth_browser(
    control, monkeypatch, recovery, outcome
):
    payload = request_config(control)
    received = []

    def dispatch(_root, method, path, headers, body):
        received.append((method, path, headers.get("X-Fapai-Recovery-Token")))
        return {"ok": True, "auth_recovery": recovery}

    monkeypatch.setattr("tools.collection_control_https.dispatch", dispatch)
    root = Path(payload["data_root"])
    marker = root / "state-read"
    probe = root / "task.watcher.probe.json"
    previous = b'{"outcome":"detail_pending","updated_at":"2026-01-01T00:00:00Z"}'
    probe.write_bytes(previous)
    # Observe the real child process, not just whether the state file was written.
    command = r"""
$ErrorActionPreference = 'Stop'
Set-PSBreakpoint -Command Read-State -Action { [IO.File]::WriteAllText($env:WATCH_MARKER, 'read') } | Out-Null
$c = $env:WATCH_FIXTURE | ConvertFrom-Json
& $env:WATCH_SCRIPT -ApiBase $c.api_base -DataRoot $c.data_root -TokenPath $c.token_path -ApiCaFile $c.ca_file -BrowserPath $env:WATCH_NO_BROWSER
"""
    result = run_process(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        root,
        extra_env={
            "WATCH_FIXTURE": json.dumps(payload),
            "WATCH_SCRIPT": str(ROOT / "scripts/watch-pc1-nas-auth-recovery.ps1"),
            "WATCH_MARKER": str(marker),
            "WATCH_NO_BROWSER": str(root / "browser-must-not-start.exe"),
            "CROW_BACKGROUND_TASK_STATUS_PATH": str(root / "task.json"),
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert received == [
        (
            "GET",
            "/api/collection/auth/recovery",
            Path(payload["token_path"]).read_text(encoding="utf-8"),
        )
    ]
    assert not (root / "runtime/pc1-nas-auth-recovery-state.json").exists()
    assert not marker.exists(), "Inactive watcher read the recovery state"
    assert not (root / "task.json").exists(), "Watcher overwrote launcher receipt"
    receipt = (root / "task.watcher.json").read_bytes()
    assert not receipt.startswith(b"\xef\xbb\xbf")
    recorded = json.loads(receipt)
    assert set(recorded) == {"outcome", "updated_at"}
    assert recorded["outcome"] == outcome
    assert probe.read_bytes() == previous


@pytest.mark.parametrize(
    "signal, error_type",
    [
        ("body_has_challenge", "AuthPagePending"),
        ("body_has_login", "AuthPagePending"),
        ("no_match", "AuthPageUnavailable"),
    ],
)
def test_probe_cli_reports_only_observed_page_evidence(
    tmp_path, monkeypatch, capsys, signal, error_type
):
    monkeypatch.setattr(
        handoff.taobao_login_health,
        "list_cdp_targets",
        lambda _: [
            {
                "type": "page",
                "id": "selected",
                "webSocketDebuggerUrl": "ws://fixture.invalid",
            }
        ],
    )
    monkeypatch.setattr(
        handoff.taobao_login_health,
        "evaluate_cdp_expression",
        lambda *_: {"result": {"result": {"value": {"html": "must-not-log"}}}},
    )
    monkeypatch.setattr(
        handoff.browserless_seed_probe,
        "summarize_list_page",
        lambda *_a, **_kw: {signal: True},
    )
    snapshot = tmp_path / "old.json"
    snapshot.write_bytes(b"unchanged")
    assert (
        handoff.main(
            [
                "--cdp-endpoint",
                "http://fixture.invalid",
                "--output-path",
                str(snapshot),
                "--required-target-id",
                "selected",
            ]
        )
        == 2
    )
    assert json.loads(capsys.readouterr().out) == {
        "ok": False,
        "official_snapshot_promoted": False,
        "error_type": error_type,
    }
    assert snapshot.read_bytes() == b"unchanged"


def failure(kind="CookieHealthPending", scope=None, **overrides):
    return json.dumps(
        {
            "ok": False,
            "official_snapshot_promoted": False,
            "error_type": kind,
            "blocking_scope": scope,
            "internal_detail": "must-not-log",
            **overrides,
        }
    )


@WINDOWS
@pytest.mark.parametrize(
    "probe_exit, refresh_allowed, raw, probe_outcome, outcome",
    [
        (
            2,
            True,
            failure(scope="seed"),
            "waiting_for_seed_auth",
            "waiting_for_seed_auth",
        ),
        (2, "true", failure(scope="seed"), "waiting_for_seed_auth", "verifying"),
        (
            0,
            True,
            '{"ok":true,"official_snapshot_promoted":true}',
            "probe_exit_zero",
            "snapshot_published",
        ),
        *[
            (2, True, raw, expected, "verification_pending")
            for raw, expected in [
                (failure(scope="detail"), "detail_pending"),
                (failure(scope="both"), "both_pending"),
                (failure("AuthPagePending"), "page_auth_pending"),
                (failure("AuthPageUnavailable"), "page_unavailable"),
                (failure("must-not-log", "seed"), "helper_error"),
                (failure(scope=["seed"]), "invalid_result"),
                (failure(scope="seed", ok="false"), "invalid_result"),
                (
                    failure(scope="seed") + "\n" + failure(scope="both"),
                    "invalid_result",
                ),
                ("{must-not-log", "invalid_result"),
                ("", "missing_result"),
            ]
        ],
    ],
)
def test_watcher_receipt_distinguishes_pending_from_confirmed_publication(
    control, monkeypatch, probe_exit, refresh_allowed, raw, probe_outcome, outcome
):
    payload = request_config(control)
    root = Path(payload["data_root"])
    target = "https://sf-item.taobao.com/sf_item/123456789.htm"
    seed = "https://sf.taobao.com/list/50025969__2.htm"
    recovery = {
        "automatic_auth_allowed": True,
        "active": {
            "recovery_id": "synthetic-recovery",
            "status": "pc1_claimed",
            "target_url": target,
        },
    }
    published = []
    requests = []

    def dispatch(_root, method, path, headers, body):
        requests.append(path)
        if method == "POST" and path == "/api/collection/auth/recovery/snapshot_ready":
            published.append(body)
        if path == "/api/collection/auth/recovery" and requests.count(path) > 1:
            return {
                "ok": True,
                "auth_recovery": {
                    **recovery,
                    "automatic_auth_allowed": refresh_allowed,
                },
            }
        return {"ok": True, "auth_recovery": recovery}

    monkeypatch.setattr("tools.collection_control_https.dispatch", dispatch)
    state_path = root / "runtime/pc1-nas-auth-recovery-state.json"
    state_path.parent.mkdir()
    state_path.write_text(
        json.dumps(
            {
                "recovery_id": "synthetic-recovery",
                "target_id": "detail-tab",
                "target_url": target,
                "prompted_at": "2026-01-01T00:00:00Z",
                "seed_target_id": "seed-tab",
                "seed_target_url": seed,
                "seed_prompted_at": "2026-01-01T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    snapshot = root / "snapshot.json"
    snapshot.write_text(
        '[{"name":"synthetic","value":"must-not-log"}]', encoding="utf-8"
    )

    class TabsOnly(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/json/list":
                self.send_error(404)
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    [
                        {"id": "detail-tab", "type": "page", "url": target},
                        {"id": "seed-tab", "type": "page", "url": seed},
                    ]
                ).encode("ascii")
            )

    command = r"""
$ErrorActionPreference = 'Stop'
function powershell.exe {
    if (-not ($args -match 'complete-pc1-inplace-auth\.ps1$')) { throw 'Unexpected child' }
    $global:LASTEXITCODE = [int]$env:WATCH_PROBE_EXIT
    if ($env:WATCH_PROBE_OUTPUT) { $env:WATCH_PROBE_OUTPUT -split "`n" }
}
$c = $env:WATCH_FIXTURE | ConvertFrom-Json
& $env:WATCH_SCRIPT -ApiBase $c.api_base -DataRoot $c.data_root -TokenPath $c.token_path `
    -ApiCaFile $c.ca_file -Port ([int]$env:WATCH_PORT) -OutputPath $env:WATCH_SNAPSHOT `
    -BrowserPath $env:WATCH_NO_BROWSER
"""
    with HTTPServer(("127.0.0.1", 0), TabsOnly) as cdp:
        thread = threading.Thread(
            target=cdp.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        thread.start()
        try:
            result = run_process(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    command,
                ],
                root,
                extra_env={
                    "WATCH_FIXTURE": json.dumps(payload),
                    "WATCH_SCRIPT": str(
                        ROOT / "scripts/watch-pc1-nas-auth-recovery.ps1"
                    ),
                    "WATCH_PORT": str(cdp.server_port),
                    "WATCH_PROBE_EXIT": str(probe_exit),
                    "WATCH_PROBE_OUTPUT": raw,
                    "WATCH_SNAPSHOT": str(snapshot),
                    "WATCH_NO_BROWSER": str(root / "browser-must-not-start.exe"),
                    "CROW_BACKGROUND_TASK_STATUS_PATH": str(root / "task.json"),
                },
            )
        finally:
            cdp.shutdown()
            thread.join(timeout=5)
    assert result.returncode == 0, result.stdout + result.stderr
    recorded = json.loads((root / "task.watcher.json").read_bytes())
    assert set(recorded) == {"outcome", "updated_at"}
    assert recorded["outcome"] == outcome
    receipt = (root / "task.watcher.probe.json").read_bytes()
    assert not receipt.startswith(b"\xef\xbb\xbf")
    assert b"must-not-log" not in receipt
    probe = json.loads(receipt)
    assert set(probe) == {"outcome", "updated_at"}
    assert probe["outcome"] == probe_outcome
    if probe_exit == 0:
        (metadata,) = published
        assert set(metadata) == {
            "recovery_id",
            "sha256",
            "cookie_count",
            "created_at_epoch",
        }
        assert metadata["cookie_count"] == 1
        assert metadata["sha256"] == hashlib.sha256(snapshot.read_bytes()).hexdigest()
    else:
        assert published == []
        assert ("/api/status" in requests) is (
            refresh_allowed is True and probe_outcome == "waiting_for_seed_auth"
        )
    state = json.loads(state_path.read_bytes())
    assert (state["status"] == "snapshot_published") is (
        outcome == "snapshot_published"
    )


@WINDOWS
@pytest.mark.parametrize(
    "script",
    ["watch-pc1-nas-auth-recovery.ps1", "register-pc1-nas-auth-recovery-task.ps1"],
)
def test_pc1_scripts_reject_remote_plaintext_before_python_or_scheduler(
    tmp_path, script
):
    target = str(ROOT / "scripts" / script).replace("'", "''")
    command = (
        "function Register-ScheduledTask { throw 'SchedulerReached' }; "
        f"& '{target}' -ApiBase 'http://198.51.100.42:8001' -Python 'missing-python.exe'"
    )
    result = run_process(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        tmp_path,
    )
    assert result.returncode != 0
    assert "require HTTPS" in result.stderr
    assert "SchedulerReached" not in result.stderr
    assert "missing-python.exe" not in result.stderr
