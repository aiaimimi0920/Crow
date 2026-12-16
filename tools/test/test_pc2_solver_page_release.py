"""A final ACK can release one healthy page created by the same live loop."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import websocket

from src.captcha_solver import CaptchaSolver
from tools import pc2_solver_auth_pending as pending
from tools import pc2_solver_execution as execution
from tools import pc2_solver_loop_control as control
from tools import pc2_solver_page_release as release
from tools.pc2_solver_maintenance import RecoveryTargets, bind_pending_navigation
from tools.test.pc2_maintenance_budget_fixtures import OPERATIONS, TARGETS
from tools.test.test_pc2_auth_ack_scope import confirmed

CDP = "http://127.0.0.1:9223"
ID = "A" * 32
WS = "ws://127.0.0.1:9223/devtools/page/" + ID


@pytest.fixture
def browser(monkeypatch):
    def create(scope="detail", operation=OPERATIONS[1]):
        url = TARGETS[scope]
        tab = {"type": "page", "id": ID, "url": url, "webSocketDebuggerUrl": WS}
        tabs = [tab, {"type": "page", "id": "borrowed", "url": url}]
        monkeypatch.setattr(execution, "fetch_json", lambda *a, **k: [])
        monkeypatch.setattr(execution, "open_maintenance_target", lambda _: tab)
        opened = getattr(execution, operation)(CDP, url)
        page = bind_pending_navigation(opened["probe_target"], "generation")
        targets = RecoveryTargets()
        targets.remember({"scope": scope, "challenge_id": "generation"}, page)
        cleanup = release.CompletedPageRelease(CDP, targets)
        state = {
            "auth_complete_pending": True,
            "auth_completion_id": "completion-fixture",
            "scope": scope,
            "challenge_id": "generation",
            "auth_complete_target_url": url,
        }
        snapshot = {
            "scope": scope,
            "completion_id": "completion-fixture",
            "expected_challenge_id": "generation",
            "status": "completed",
            "refreshed": True,
        }
        ack = dict(
            confirmed(scope), source="pc2_local_solver", cookie_snapshot=snapshot
        )
        stage = {
            "challenge_id": None,
            "paused": False,
            "manual_only": False,
            "manual_required": False,
            "force_reset_required": False,
            "node_solver_blocked": False,
        }
        status = {
            "scopes": {scope: stage},
            "running": False,
            "queued": False,
            "nas_solver_active": False,
            "global_manual_pause_active": False,
        }
        summary = {
            "href": url,
            "authenticatedPage": True,
            "readyState": "complete",
            "hasSlider": False,
            "challengePresent": False,
            "loginRequired": False,
            "hardBlock": False,
            "explicitFailure": False,
        }
        socket, connect, send, read = Mock(), Mock(), Mock(), Mock()
        read.return_value = tabs
        connect.return_value = socket
        send.return_value = {"success": True}
        events = []
        monkeypatch.setattr(pending, "_load_fallback_state", lambda: dict(state))
        monkeypatch.setattr(pending, "_save_fallback_state", lambda _: None)
        monkeypatch.setattr(pending, "_reset_fallback_state", dict)
        monkeypatch.setattr(pending, "notify_auth_complete", lambda *a, **k: dict(ack))
        monkeypatch.setattr(control, "nas_auth_recovery_client_enabled", lambda: False)
        monkeypatch.setattr(control, "log_event", lambda _: None)
        monkeypatch.setattr(release, "log_event", events.append)
        monkeypatch.setattr(release, "active_manual_window", lambda: None)
        monkeypatch.setattr(release, "fetch_json", read)
        monkeypatch.setattr(websocket, "create_connection", connect)
        monkeypatch.setattr(
            CaptchaSolver, "_page_challenge_summary", lambda *a, **kw: summary
        )
        monkeypatch.setattr(CaptchaSolver, "_send_cdp", send)
        return SimpleNamespace(
            url=url,
            tab=tab,
            tabs=tabs,
            page=page,
            targets=targets,
            cleanup=cleanup,
            state=state,
            snapshot=snapshot,
            ack=ack,
            stage=stage,
            status=status,
            summary=summary,
            socket=socket,
            connect=connect,
            send=send,
            read=read,
            events=events,
        )

    return create


def poll(b):
    return control.process_pending_control_actions(
        api_base_url="https://nas.invalid",
        cdp_endpoint=CDP,
        expected_node_id="pc2",
        poll_seconds=0,
        last_probe_target=None,
        last_auth_confirmed_at=0,
        on_confirmed=b.cleanup.confirmed,
    )


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("scope", TARGETS)
def test_final_ack_releases_exact_page_on_next_status_once(browser, scope, operation):
    b = browser(scope, operation)
    b.ack["auth_state_confirmed"] = False
    assert poll(b)["handled"]
    b.cleanup.consume(b.status)
    b.read.assert_not_called()
    b.ack["auth_state_confirmed"] = True
    assert poll(b)["reset_probe_counter"]
    b.read.assert_not_called()
    b.cleanup.consume(b.status)
    b.cleanup.consume(b.status)
    b.read.assert_called_once()
    b.connect.assert_called_once_with(WS, suppress_origin=True, timeout=2)
    b.send.assert_called_once()
    assert b.send.call_args.args == ("Target.closeTarget", {"targetId": ID})
    b.socket.close.assert_called_once()
    assert b.events == [
        {
            "kind": "maintenance_page_release",
            "scope": scope,
            "reason": "close_acknowledged",
        }
    ]
    assert not b.targets.by_scope


@pytest.mark.parametrize(
    "part, key, value",
    [
        ("page", "_challenge_id", "old"),
        ("page", "_target_cdp_endpoint", "http://pc1"),
        ("page", "_navigation_unconfirmed", True),
        ("page", "_maintenance_owned", False),
        ("page", "_target_id", "../target"),
        ("state", "auth_complete_target_url", TARGETS["seed"]),
        ("snapshot", "scope", "seed"),
        ("snapshot", "expected_challenge_id", "old"),
        ("snapshot", "completion_id", "other"),
        ("snapshot", "refreshed", False),
        ("snapshot", "status", "running"),
        ("ack", "source", "pc1"),
        ("stage", "challenge_id", "new"),
        ("stage", "manual_required", True),
        ("stage", "force_reset_required", True),
        ("status", "running", True),
        ("status", "operator_paused", True),
        ("status", "global_manual_pause_active", True),
        ("status", "scopes", {}),
        ("status", "queued", True),
    ],
)
def test_no_cleanup_on_unowned_or_busy_state(browser, part, key, value):
    b = browser()
    getattr(b, part)[key] = value
    assert poll(b)["reset_probe_counter"]
    b.cleanup.consume(b.status)
    b.read.assert_not_called()


@pytest.mark.parametrize(
    "case",
    ["missing", "only", "duplicate", "moved", "manual", "bad", "socket", "login"],
)
def test_preserve_last_or_repurposed_page_without_attaching(browser, case):
    b = browser("seed")
    poll(b)
    if case == "missing":
        b.tab["id"] = "different"
    elif case == "only":
        b.tabs.pop()
    elif case == "duplicate":
        b.tabs.append(dict(b.tab))
    elif case == "moved":
        b.tab["url"] = b.url.replace("page=2", "page=3")
    elif case == "manual":
        b.tab["url"] += "&__captcha_manual_popup=1"
    elif case == "bad":
        b.tabs.append(None)
    elif case == "socket":
        b.tab["webSocketDebuggerUrl"] = "ws://remote.invalid/devtools/page/" + ID
    else:
        b.tab["url"] = "https://login.taobao.com/"
    b.cleanup.consume(b.status)
    b.connect.assert_not_called()
    b.send.assert_not_called()


@pytest.mark.parametrize(
    "delta",
    [
        {"challengePresent": True},
        {"readyState": "loading"},
        {"authenticatedPage": False},
        {"hasSlider": True},
        {"probeFailed": True},
        {"loginRequired": True},
        {"href": TARGETS["detail"].replace("123", "456")},
        {"explicitFailure": True},
    ],
)
def test_live_document_must_still_be_healthy(browser, delta):
    b = browser()
    poll(b)
    b.summary.update(delta)
    b.cleanup.consume(b.status)
    b.send.assert_not_called()
    b.socket.close.assert_called_once()


@pytest.mark.parametrize("case", ["manual", "new_owner", "expired", "missing_stage_id"])
def test_permission_is_single_use_when_status_changes(browser, case, monkeypatch):
    b = browser()
    poll(b)
    if case == "manual":
        windows = iter([None, {"status": "active"}])
        monkeypatch.setattr(release, "active_manual_window", lambda: next(windows))
    elif case == "new_owner":
        b.targets.by_scope["detail"] = dict(b.page)
    elif case == "expired":
        future = release.time.monotonic() + 31
        monkeypatch.setattr(release, "time", SimpleNamespace(monotonic=lambda: future))
    else:
        b.stage.pop("challenge_id")
    b.cleanup.consume(b.status)
    b.cleanup.consume(b.status)
    b.send.assert_not_called()


@pytest.mark.parametrize("path", ["local", "recovered"])
def test_immediate_ack_uses_same_release_hook(browser, monkeypatch, path):
    b = browser()
    status = {
        "challenge_id": "generation",
        "scope": "detail",
        "last_request": {"target_url": b.url, "node_id": "pc2"},
    }
    if path == "local":
        monkeypatch.setattr(pending, "log_event", lambda _: None)
        monkeypatch.setattr(pending, "read_solver_status", lambda _: status)
        monkeypatch.setattr(
            pending, "_new_auth_completion_id", lambda: "completion-fixture"
        )
        result = pending.confirm_local_solver_success(
            "https://nas.invalid",
            status,
            b.url,
            CDP,
            "pc2",
            on_confirmed=b.cleanup.confirmed,
        )
        assert result["confirmed"]
    else:
        monkeypatch.setattr(
            control, "check_cdp_browser_for_authenticated_target", lambda *_: b.page
        )
        monkeypatch.setattr(
            control, "_mark_auth_complete_pending", lambda *_a, **_kw: b.state
        )
        result = control.recover_stale_pause(
            "https://nas.invalid",
            CDP,
            status,
            [b.url],
            "pc2",
            0,
            on_confirmed=b.cleanup.confirmed,
        )
        assert result["reset_probe_counter"]
    b.send.assert_not_called()
    b.cleanup.consume(b.status)
    b.send.assert_called_once()


def test_uncertain_close_is_never_replayed_or_logged_verbatim(browser):
    b = browser()
    poll(b)
    b.send.side_effect = TimeoutError("private sample")
    b.cleanup.consume(b.status)
    b.cleanup.consume(b.status)
    b.socket.close.assert_called_once()
    b.send.assert_called_once()
    assert b.events == [
        {
            "kind": "maintenance_page_release",
            "scope": "detail",
            "reason": "release_unavailable",
            "error_type": "TimeoutError",
        }
    ]


@pytest.fixture
def loading(browser, monkeypatch):
    b = browser()
    b.elapsed = 0.0
    monkeypatch.setattr(release, "time", SimpleNamespace(monotonic=lambda: b.elapsed))
    b.summary["readyState"] = "interactive"
    b.frame = {"id": ID, "loaderId": "private-loader", "url": b.url}
    b.close = Mock(return_value={"success": True})

    def command(method, args, *, deadline):
        if method == "Page.getFrameTree":
            assert args == {}
            return {"frameTree": {"frame": dict(b.frame)}}
        assert method == "Target.closeTarget"
        assert args == {"targetId": ID}
        return b.close()

    b.send.side_effect = command
    assert poll(b)["reset_probe_counter"]
    return b


def test_slow_resources_allow_one_fresh_close_after_load(loading):
    b = loading
    b.cleanup.consume(b.status)
    assert b.events == [
        {
            "kind": "maintenance_page_release_waiting",
            "scope": "detail",
            "reason": "interactive",
        }
    ]
    assert b.socket.close.call_count == 1
    for b.elapsed in (5, 10, 15, 20, 25, 30):
        b.cleanup.consume(b.status)
    b.close.assert_not_called()
    b.read.assert_called_once()
    b.summary["readyState"] = "complete"
    b.elapsed = 35
    b.cleanup.consume(b.status)
    b.cleanup.consume(b.status)
    b.close.assert_called_once()
    assert b.socket.close.call_count == b.read.call_count == 2
    assert b.events[-1]["reason"] == "close_acknowledged"
    assert b.events[-1]["rechecked"] is True
    assert "private" not in repr(b.events)
    assert not b.targets.by_scope


@pytest.mark.parametrize(
    "change",
    [
        "window",
        "busy",
        "status_error",
        "ownership",
        "new_request",
        "expired",
        "operator",
    ],
)
def test_intervening_control_change_revokes_waiting_document(
    loading, monkeypatch, change
):
    b = loading
    b.cleanup.consume(b.status)
    b.elapsed = 45 if change == "expired" else 10
    status = dict(b.status)
    if change == "window":
        monkeypatch.setattr(release, "active_manual_window", lambda: True)
    elif change == "busy":
        status["running"] = True
    elif change == "status_error":
        status = {"error": "private"}
    elif change == "ownership":
        b.page["_maintenance_owned"] = False
    elif change == "new_request":
        status["scopes"] = {"detail": dict(b.stage, challenge_id="next")}
    elif change == "operator":
        status["operator_paused"] = True
    b.cleanup.consume(status)
    monkeypatch.setattr(release, "active_manual_window", lambda: False)
    b.page["_maintenance_owned"] = True
    b.elapsed += 35 if change == "expired" else 25
    b.summary["readyState"] = "complete"
    b.cleanup.consume(b.status)
    b.close.assert_not_called()
    b.read.assert_called_once()
    assert b.cleanup.ready is None


@pytest.mark.parametrize(
    "change",
    [
        "still_interactive",
        "challenge",
        "bad_payload",
        "probe_failure",
        "manual_url",
        "different_loader",
        "frame_replaced",
        "subframe",
        "missing_loader",
        "navigated",
    ],
)
def test_fresh_inspection_must_confirm_same_complete_document(loading, change):
    b = loading
    b.cleanup.consume(b.status)
    b.elapsed = 35
    if change != "still_interactive":
        b.summary["readyState"] = "complete"
    if change == "challenge":
        b.summary["challengePresent"] = True
    elif change == "bad_payload":
        b.summary["authenticatedPage"] = False
    elif change == "probe_failure":
        b.summary["probeFailed"] = True
    elif change == "manual_url":
        b.tab["url"] += "?__captcha_manual_popup=1"
    elif change == "different_loader":
        b.frame["loaderId"] = "reloaded-at-same-url"
    elif change == "frame_replaced":
        b.frame["id"] = "other"
    elif change == "subframe":
        b.frame["parentId"] = "parent"
    elif change == "missing_loader":
        del b.frame["loaderId"]
    elif change == "navigated":
        b.frame["url"] = b.summary["href"] = b.url + "?different=1"
    b.cleanup.consume(b.status)
    b.cleanup.consume(b.status)
    b.close.assert_not_called()
    assert b.read.call_count == 2
    assert b.cleanup.ready is None
    assert "private" not in repr(b.events)


@pytest.mark.parametrize("phase", ["initial", "recheck", "close"])
def test_unconfirmed_io_revokes_waiting_grant_without_replay(loading, phase):
    b = loading
    if phase == "initial":
        b.send.side_effect = TimeoutError("private")
    b.cleanup.consume(b.status)
    b.elapsed = 35
    b.summary["readyState"] = "complete"
    if phase == "recheck":
        b.send.side_effect = TimeoutError("private")
    elif phase == "close":
        b.close.side_effect = TimeoutError("private")
    b.cleanup.consume(b.status)
    b.cleanup.consume(b.status)
    assert b.cleanup.ready is None
    assert b.close.call_count == int(phase == "close")
    assert b.events[-1]["reason"] == "release_unavailable"
    assert "private" not in repr(b.events)
