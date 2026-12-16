"""Retire a completed PC2 maintenance page, never a borrowed browser tab."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import cast
from urllib.parse import parse_qs, urlsplit

from src.collection.adapters.taobao_auth_target import (
    browser_target_matches,
    same_auth_target,
)
from tools.internal_api_http import fetch_json
from tools.pc2_solver_maintenance import RecoveryTargets, valid_target_directory
from tools.pc2_solver_manual_window import active_manual_window
from tools.pc2_solver_scope_policy import operator_pause_active
from tools.pc2_solver_transport import log_event

# The ACK can precede the document load event by ~26s on detail pages.
# Never block a poll waiting for it, or repeat an attempted close.
_FIRST_CHECK_TTL = 30
_RECHECK_AFTER = 32
_RECHECK_TTL = 45


@dataclass(frozen=True)
class _Document:
    loader: str
    href: str


@dataclass(frozen=True)
class _Grant:
    scope: str
    page: dict[str, object]
    original: dict[str, object]
    created: float
    document: _Document | None = None


def _idle(status: dict[str, object], scope: str) -> bool:
    scopes = status.get("scopes")
    stage = scopes.get(scope) if isinstance(scopes, dict) else None
    return (
        isinstance(stage, dict)
        and not status.get("error")
        and not operator_pause_active(status)
        and all(
            status.get(key) is False
            for key in (
                "running",
                "queued",
                "nas_solver_active",
                "global_manual_pause_active",
            )
        )
        and "challenge_id" in stage
        and stage["challenge_id"] in ("", None)
        and all(
            stage.get(key) is False
            for key in (
                "paused",
                "manual_required",
                "manual_only",
                "force_reset_required",
                "node_solver_blocked",
            )
        )
    )


def _business_url(scope: str, expected: str, actual: object) -> bool:
    if not isinstance(actual, str) or not same_auth_target(scope, expected, actual):
        return False
    query = parse_qs(urlsplit(actual).query, keep_blank_values=True)
    return not {key.lower() for key in query} & {
        "x5secdata",
        "x5step",
        "__captcha_manual_popup",
        "__captcha_worker_master",
    }


def _document(tree: object, target_id: str, href: object) -> _Document | None:
    root = tree.get("frameTree") if isinstance(tree, dict) else None
    frame = root.get("frame") if isinstance(root, dict) else None
    if not isinstance(frame, dict) or frame.get("parentId"):
        return None
    loader = frame.get("loaderId")
    if (
        frame.get("id") != target_id
        or not isinstance(href, str)
        or frame.get("url") != href
        or not isinstance(loader, str)
        or not loader.strip()
    ):
        return None
    return _Document(loader, href)


def _release(endpoint: str, grant: _Grant, expires: float) -> str | _Document:
    import websocket

    from src.captcha_solver import CaptchaSolver

    scope, page = grant.scope, grant.original
    target_id = cast(str, page["_target_id"])
    expected = cast(str, page["_target_url"])
    ws = "ws://" + urlsplit(endpoint).netloc + "/devtools/page/" + target_id
    if page.get("_target_ws_url") != ws:
        return "identity_changed"
    deadline = min(expires, time.monotonic() + 5)
    tabs = fetch_json(endpoint + "/json/list", timeout=2)
    if not valid_target_directory(tabs):
        return "directory_invalid"
    pages = [tab for tab in tabs if tab["type"] == "page"]
    if len(pages) < 2 or len({tab["id"] for tab in pages}) != len(pages):
        return "directory_unsafe"
    tab = next((tab for tab in pages if tab["id"] == target_id), None)
    if tab is None:
        return "already_gone"
    if tab.get("webSocketDebuggerUrl") != ws or not _business_url(
        scope, expected, tab["url"]
    ):
        return "identity_changed"

    # Attach to exactly one existing page, without normal browser preparation,
    # activation, input, navigation, or a retry on a lost close acknowledgement.
    solver = CaptchaSolver(cdp_endpoint=endpoint, target_url=expected)
    solver.ws = websocket.create_connection(ws, suppress_origin=True, timeout=2)
    try:
        summary = solver._page_challenge_summary(deadline=deadline)
        ready = summary.get("readyState")
        if (
            ready not in ("complete", "interactive")
            or summary.get("authenticatedPage") is not True
            or summary.get("probeFailed")
            or not _business_url(scope, expected, summary.get("href"))
            or any(
                summary.get(key) is not False
                for key in (
                    "challengePresent",
                    "loginRequired",
                    "hardBlock",
                    "explicitFailure",
                    "hasSlider",
                )
            )
        ):
            return "page_not_ready"
        # Only an already authenticated main document waiting on subresources
        # qualifies. A reload at the very same URL is a different document.
        if ready == "interactive" or grant.document is not None:
            if active_manual_window() or time.monotonic() >= deadline:
                return "deferred"
            tree = solver._send_cdp("Page.getFrameTree", {}, deadline=deadline)
            document = _document(tree, target_id, summary.get("href"))
            if document is None:
                return "identity_changed"
            if grant.document is None:
                return document
            if document != grant.document:
                return "identity_changed"
            if ready != "complete":
                return "page_not_ready"
        if active_manual_window() or time.monotonic() >= deadline:
            return "deferred"
        reply = solver._send_cdp(
            "Target.closeTarget", {"targetId": target_id}, deadline=deadline
        )
        return (
            "close_acknowledged"
            if isinstance(reply, dict) and reply.get("success") is True
            else "close_unconfirmed"
        )
    finally:
        solver._close_solver_ws()


class CompletedPageRelease:
    """Keep the one-shot cleanup permission in this loop, never in persisted state."""

    def __init__(self, endpoint: str, targets: RecoveryTargets):
        self.endpoint = endpoint.rstrip("/")
        self.targets = targets
        self.ready: _Grant | None = None

    def confirmed(self, state: dict[str, object], result: dict[str, object]) -> None:
        """Called only after the normal final ACK check and pending-state reset."""
        self.ready = None
        scope = state.get("scope")
        if (
            not isinstance(scope, str)
            or scope not in ("seed", "detail")
            or self.endpoint
            not in (
                "http://127.0.0.1:9223",
                "http://localhost:9223",
            )
        ):
            return
        page = self.targets.by_scope.get(scope)
        snapshot = result.get("cookie_snapshot")
        challenge = state.get("challenge_id")
        completion = state.get("auth_completion_id")
        if (
            not page
            or page.get("_maintenance_owned") is not True
            or page.get("_navigation_unconfirmed")
            or str(page.get("_target_cdp_endpoint") or "").rstrip("/") != self.endpoint
            or not isinstance(page.get("_target_id"), str)
            or not re.fullmatch(r"[a-fA-F0-9]{32}", page["_target_id"])
            or not isinstance(challenge, str)
            or not challenge
            or not isinstance(completion, str)
            or not completion
            or not isinstance(snapshot, dict)
            or result.get("source") != "pc2_local_solver"
            or result.get("scope") != scope
            or snapshot.get("scope") != scope
            or result.get("completion_id") != completion
            or snapshot.get("completion_id") != completion
            or snapshot.get("status") != "completed"
            or snapshot.get("refreshed") is not True
            or snapshot.get("expected_challenge_id") != challenge
            or page.get("_challenge_id") != challenge
            or not browser_target_matches(
                scope, page.get("_target_url"), state.get("auth_complete_target_url")
            )
        ):
            return
        self.ready = _Grant(scope, page, dict(page), time.monotonic())

    def consume(self, status: dict[str, object]) -> None:
        if self.ready is None:
            return
        grant = self.ready
        scope, page = grant.scope, grant.page
        self.ready = None
        if self.targets.by_scope.get(scope) is not page:
            return
        event: dict[str, object] = {
            "kind": "maintenance_page_release",
            "scope": scope,
            "reason": "deferred",
        }
        recheck = grant.document is not None
        expires = grant.created + (_RECHECK_TTL if recheck else _FIRST_CHECK_TTL)
        try:
            now = time.monotonic()
            if (
                page == grant.original
                and grant.created <= now < expires
                and _idle(status, scope)
                and not active_manual_window()
            ):
                if recheck and now < grant.created + _RECHECK_AFTER:
                    self.ready = grant
                    return
                if recheck:
                    event["rechecked"] = True
                result = _release(self.endpoint, grant, expires)
                if isinstance(result, _Document):
                    if time.monotonic() < expires and not active_manual_window():
                        self.ready = _Grant(
                            scope, page, grant.original, grant.created, result
                        )
                        event.update(
                            kind="maintenance_page_release_waiting",
                            reason="interactive",
                        )
                else:
                    event["reason"] = result
        except Exception as error:  # noqa: BLE001 -- never replay a completed ACK for cleanup
            event.update(reason="release_unavailable", error_type=type(error).__name__)
        if self.ready is None and self.targets.by_scope.get(scope) is page:
            del self.targets.by_scope[scope]
        log_event(event)
