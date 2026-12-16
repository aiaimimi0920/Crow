"""Exercise the scheduled human handoff; no browser, credentials or live API."""

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import taobao_inplace_auth_handoff as handoff

ROOT = Path(__file__).resolve().parents[2]
SEED = "https://sf.taobao.com/list/50025969__2.htm?location_code=11&page=2"
DETAIL = "https://sf-item.taobao.com/sf_item/123456.htm"
LIST = '<script id="sf-item-list-data">{"data":[]}</script>'


@pytest.mark.parametrize(
    "target, html",
    [
        (SEED.replace("page=2", "page=3"), LIST),
        (SEED, LIST.replace('{"data":[]}', "{}")),
        (DETAIL, "detail"),
    ],
)
def test_wrong_list_identity_or_payload_never_exports(
    monkeypatch, tmp_path, target, html
):
    monkeypatch.setattr(
        handoff,
        "_healthy_open_taobao_page",
        lambda *a, **kw: {
            "kind": "list",
            "html": html,
            "url": target,
        },
    )
    monkeypatch.setattr(
        handoff.browserless_seed_probe,
        "export_cdp_cookies",
        lambda *a, **kw: pytest.fail("unexpected export"),
    )
    with pytest.raises(handoff.AuthPageUnavailable):
        handoff.complete_inplace_auth(
            cdp_endpoint="unused",
            output_path=tmp_path / "out",
            allow_list_only=True,
            required_target_id="selected",
            scope="seed",
            target_url=SEED,
        )


@pytest.mark.parametrize(
    "value",
    [
        {},
        {"scope": "unknown", "target_url": SEED},
        {"scope": "seed", "target_url": 1},
        {"scope": "seed", "target_url": SEED, "extra": 1},
        {"scope": "detail", "target_url": "a" * 8192},
    ],
)
def test_invalid_stage_never_downgrades_to_legacy(value):
    with pytest.raises(ValueError):
        handoff._read_stage(io.BytesIO(json.dumps(value).encode()))


@pytest.mark.parametrize("scope", ["seed", "detail"])
def test_http_redirect_to_different_identity_is_not_healthy(monkeypatch, scope):
    response = SimpleNamespace(
        status_code=200, text="detail" * 300, url=DETAIL.replace("123456", "123457")
    )
    session = SimpleNamespace(get=lambda *a, **kw: response)
    monkeypatch.setattr(
        handoff.browserless_seed_probe,
        "build_session_from_playwright_cookies",
        lambda _: session,
    )
    monkeypatch.setattr(
        handoff.browserless_seed_probe,
        "probe_seed_page",
        lambda *a, **kw: {
            "status": 200,
            "final_url": SEED.replace("page=2", "page=3"),
            "has_script": True,
        },
    )
    monkeypatch.setattr(
        handoff.taobao_login_health,
        "classify_taobao_health",
        lambda *a, **kw: {"healthy": True},
    )
    result = handoff._validate_cookie_http(
        [],
        DETAIL if scope == "detail" else "",
        user_agent="fixture",
        allow_list_only=scope == "seed",
        scope=scope,
        target_url=SEED if scope == "seed" else DETAIL,
    )
    assert not result["healthy"]


FAKE_CONTROL = r"""
function Invoke-Pc1RecoveryApi {
    param($Python,$ApiBase,$DataRoot,$TokenPath,$ApiCaFile,$Action,$Body)
    if ($Action -eq 'snapshot_ready') {
        [IO.File]::WriteAllText($env:STAGE_ACK, ($Body | ConvertTo-Json -Compress))
        return @{ok=$true}
    }
    if ($Action -ne 'status') { throw 'Unexpected control operation' }
    $r=$env:STAGE_JOB | ConvertFrom-Json
    if ($script:seen -and $env:STAGE_MODE -eq 'changed') { $r.active.challenge_id='different' }
    if ($script:seen -and $env:STAGE_MODE -eq 'paused') { $r.automatic_auth_allowed=$false }
    $script:seen=$true
    return @{ok=$true;auth_recovery=$r}
}
"""

FAKE_BOUNDARIES = r"""
import os,sys,json
from pathlib import Path
sys.path.insert(0,os.environ["STAGE_ROOT"])
from tools import taobao_inplace_auth_handoff as h
if os.environ["STAGE_MODE"] in ("wrong_receipt","invalid_candidate"):
    Path(sys.argv[sys.argv.index("--output-path")+1]).write_text("[]",encoding="utf8")
    scope="detail" if os.environ["STAGE_MODE"]=="wrong_receipt" else "seed"
    print(json.dumps(dict(ok=True,official_snapshot_promoted=True,validated_scope=scope)))
    sys.exit(0)
url=os.environ["STAGE_TARGET"]
assert url not in sys.argv
is_list="/list/" in url
def selected(*a,required_target_id,require_detail):
    assert required_target_id=="owned" and require_detail is not is_list
    return dict(kind="list" if is_list else "detail",html=os.environ["STAGE_HTML"],url=url)
def health(cookies,detail_url,*,scope,target_url,allow_list_only,user_agent):
    assert scope==("seed" if is_list else "detail") and target_url==url
    assert allow_list_only is is_list
    return dict(healthy=True,detail_http_healthy=not is_list,list_healthy_samples=int(is_list),
                list_only_mode=is_list)
h._healthy_open_taobao_page=selected
h._validate_cookie_http=health
h.browserless_seed_probe.export_cdp_cookies=lambda *a,**kw:[{"name":"fixture","value":"private-test-value","domain":".taobao.com"}]
h.browserless_seed_probe.resolve_cdp_user_agent=lambda _: "fixture"
h.browserless_seed_probe.write_cookie_snapshot=lambda cookies,p:p.write_text(json.dumps(cookies),encoding="utf8")
sys.exit(h.main())
"""


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell watcher")
@pytest.mark.parametrize(
    "scope,mode,expected",
    [
        ("seed", "ok", "snapshot_published"),
        ("detail", "ok", "snapshot_published"),
        ("seed", "changed", "stage_changed"),
        ("detail", "paused", "stage_changed"),
        ("seed", "wrong_receipt", "verification_pending"),
        ("seed", "invalid_candidate", "verification_pending"),
        ("seed", "old_peer", "stage_not_ready"),
        ("seed", "wrong_target", "stage_not_ready"),
        ("detail", "closed_after_prompt", "waiting_for_auth_tab"),
    ],
)
def test_scheduled_watcher_binds_human_verification_to_stage(
    tmp_path, scope, mode, expected
):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for name in (
        "watch-pc1-nas-auth-recovery",
        "project-environment",
        "project-data-root",
        "collection-api-origin",
        "resolve-pc1-auth-python",
        "pc1-auth-recovery-policy",
    ):
        shutil.copyfile(ROOT / "scripts" / (name + ".ps1"), scripts / (name + ".ps1"))
    browser = scripts / "start-taobao-cdp-browser"
    browser.mkdir()
    for path in [browser / "http-and-pages.ps1", browser / "browser-processes.ps1"]:
        path.write_text("# offline", encoding="utf8")
    for name in ("start-taobao-cdp-browser.ps1", "complete-pc1-inplace-auth.ps1"):
        (scripts / name).write_text("exit 99", encoding="utf8")
    (scripts / "pc1-recovery-http.ps1").write_text(FAKE_CONTROL, encoding="utf8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools/taobao_inplace_auth_handoff.py").write_text(
        FAKE_BOUNDARIES, encoding="utf8"
    )
    state = tmp_path / "runtime/pc1-nas-auth-recovery-state.json"
    state.parent.mkdir()
    target = SEED if scope == "seed" else DETAIL
    job = {
        "automatic_auth_allowed": True,
        "stage_auth_protocol": 2,
        "pc2_stage_auth_ready": "true" if mode == "old_peer" else True,
        "active": {
            "recovery_id": "fixture",
            "status": "pc1_claimed",
            "challenge_id": "test",
            "scope": scope,
            "target_url": DETAIL if mode == "wrong_target" else target,
        },
    }
    state.write_text(
        json.dumps(
            {
                "recovery_id": "fixture",
                "target_id": "owned",
                "target_url": target,
                "prompted_at": "2026-01-01T00:00:00Z",
                "auth_window_opened_at": "2026-01-01T00:00:00Z",
            }
        ),
        encoding="utf8",
    )
    ack = tmp_path / "ack.json"
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text('[{"name":"old"}]', encoding="utf8")
    env = {
        **os.environ,
        "STAGE_ACK": str(ack),
        "STAGE_ROOT": str(ROOT),
        "STAGE_TARGET": target,
        "STAGE_JOB": json.dumps(job),
        "STAGE_MODE": mode,
        "STAGE_HTML": LIST,
        "CROW_BACKGROUND_TASK_STATUS_PATH": str(tmp_path / "task.json"),
    }

    class Tabs(BaseHTTPRequestHandler):
        def do_GET(self):
            assert self.path == "/json/list"
            self.send_response(200)
            self.end_headers()
            tabs = [{"type": "page", "url": target, "id": "owned"}]
            if mode == "closed_after_prompt":
                tabs = []
            self.wfile.write(json.dumps(tabs).encode())

    with HTTPServer(("127.0.0.1", 0), Tabs) as http:
        thread = threading.Thread(
            target=http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        thread.start()
        try:
            result = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-File",
                    str(scripts / "watch-pc1-nas-auth-recovery.ps1"),
                    "-ApiBase",
                    "https://example.invalid",
                    "-DataRoot",
                    str(tmp_path),
                    "-Port",
                    str(http.server_port),
                    "-Python",
                    sys.executable,
                    "-OutputPath",
                    str(snapshot),
                ],
                cwd=tmp_path,
                env=env,
                check=False,
                capture_output=True,
                timeout=60,
            )
        finally:
            http.shutdown()
            thread.join(timeout=5)
    assert result.returncode == int(expected == "verification_pending"), (
        result.stdout + result.stderr
    )
    assert (
        json.loads((tmp_path / "task.watcher.json").read_bytes())["outcome"] == expected
    )
    assert ack.exists() is (expected == "snapshot_published")
    if mode == "closed_after_prompt":
        saved = json.loads(state.read_bytes())
        assert saved["target_id"] == "owned"
        assert saved["prompted_at"] == "2026-01-01T00:00:00Z"
        assert not (tmp_path / "task.watcher.probe.json").exists()
    if ack.exists():
        assert set(json.loads(ack.read_bytes())) == {
            "recovery_id",
            "cookie_count",
            "sha256",
            "created_at_epoch",
        }
        assert json.loads(ack.read_bytes())["cookie_count"] == 1
        assert (
            json.loads(ack.read_bytes())["sha256"]
            == hashlib.sha256(snapshot.read_bytes()).hexdigest()
        )
        assert b"private-test-value" in snapshot.read_bytes()
    else:
        assert snapshot.read_bytes() == b'[{"name":"old"}]'
    assert not list(tmp_path.glob("*.stage-candidate"))
    assert b"private-test-value" not in result.stdout + result.stderr
