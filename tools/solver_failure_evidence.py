"""Passive failure accounting. Observed symptoms never authorize solver actions."""

import re
from collections import Counter

FAILURES = {
    "cdp_unavailable",
    "deadline_exceeded",
    "challenge_retry_exhausted",
    "max_attempts_exceeded",
    "challenge_loading",
    "manual_required",
    "cancelled",
    "slider_not_found",
    "slider_endpoint_unconfirmed",
    "timeout",
    "execution_unavailable",
}
INTERRUPTIONS = {
    "local_solver_error",
    "local_solver_execution_timeout",
    "local_solver_process_error",
    "local_solver_process_no_result",
}
GUARD_EVENTS = {
    "browser_tab_guard_unavailable",
    "browser_tab_overflow",
    "browser_tab_overflow_restart",
}
RUNTIME_EVENTS = (
    INTERRUPTIONS
    | GUARD_EVENTS
    | {
        "local_solver_boot",
        "local_solver_process_start_error",
        "local_solver_heartbeat_write_error",
        "local_solver_execution_blocked",
        "waiting_for_manual_auth",
        "solver_cooldown_active",
        "status_error",
        "loop_error",
        "maintenance_page_release",
        "maintenance_page_release_waiting",
        "detail_auth_probe_unverified",
        "nas_auth_recovery",
        "pc1_manual_escalation_check",
    }
)
RELEASE_REASONS = {
    "identity_changed",
    "directory_invalid",
    "directory_unsafe",
    "already_gone",
    "page_not_ready",
    "deferred",
    "close_acknowledged",
    "close_unconfirmed",
    "release_unavailable",
}
PROBE_REASONS = {
    "context_missing",
    "response_missing",
    "http_client_error",
    "http_server_error",
    "challenge_or_login",
    "payload_missing",
    "target_changed",
}
REQUEST_FAILURES = {"heartbeat_request_failed", "status_request_failed"}
REQUEST_ERRORS = {
    "HTTPError",
    "ReadTimeout",
    "ConnectTimeout",
    "TimeoutError",
    "ConnectionError",
    "SSLError",
    "JSONDecodeError",
    "OSError",
}
RECOVERY_REASONS = REQUEST_FAILURES | {
    "heartbeat_rejected",
    "status_invalid",
    "stage_receipt_rejected",
    "stage_probe_failed",
    "stage_probe_unavailable",
    "stage_result_conflict",
    "detail_result_unconfirmed",
    "import_receipt_missing",
    "scope_invalid",
}


def failure_reason(reason):
    if isinstance(reason, str) and reason in FAILURES:
        return reason
    return "other" if reason else None


def _bounded(value):
    return type(value) in (float, int) and 0 <= value < 1e12


def _release_reason(reason):
    return reason if isinstance(reason, str) and reason in RELEASE_REASONS else "other"


def challenge_failure_evidence(event):
    evidence = {}
    if "code" in event:
        code = event["code"]
        evidence["code"] = (
            code
            if isinstance(code, str)
            and re.fullmatch(r"error:[0-9]{1,6}|none|other", code)
            else "other"
        )
    if type(event.get("retryable")) is bool:
        evidence["retryable"] = event["retryable"]
    for key, allowed, fallback in (
        ("code_kind", {"absent", "numeric", "opaque", "invalid"}, "invalid"),
        ("ready_state", {"loading", "interactive", "complete", "unknown"}, "unknown"),
    ):
        if key in event:
            value = event[key]
            evidence[key] = (
                value if isinstance(value, str) and value in allowed else fallback
            )
    for key in ("target_ready", "probe_failed"):
        if type(event.get(key)) is bool:
            evidence[key] = event[key]
    return evidence


def runtime_evidence(event):
    """Keep control events without exception strings, page IDs or response bodies."""
    data = {}
    kind = event["kind"]
    if kind in ("maintenance_page_release", "maintenance_page_release_waiting"):
        if kind == "maintenance_page_release":
            data["reason"] = _release_reason(event.get("reason"))
            if event.get("rechecked") is True:
                data["rechecked"] = True
        if event.get("scope") in ("seed", "detail"):
            data["scope"] = event["scope"]
    elif kind in ("detail_auth_probe_unverified", "nas_auth_recovery"):
        allowed = (
            PROBE_REASONS
            if kind == "detail_auth_probe_unverified"
            else RECOVERY_REASONS
        )
        reason = event.get("reason")
        if isinstance(reason, str) and reason in allowed:
            data["reason"] = reason
        if kind == "nas_auth_recovery" and event.get("action") in (
            "recovery_failed",
            "control_unavailable",
        ):
            data["action"] = event["action"]
            error = event.get("error_type")
            if (
                data["action"] == "control_unavailable"
                and data.get("reason") in REQUEST_FAILURES
                and isinstance(error, str)
                and error in REQUEST_ERRORS
            ):
                data["error_type"] = error
    elif kind == "browser_tab_guard_unavailable":
        data["timeout"] = event.get("error_type") == "TimeoutError"
    elif kind == "pc1_manual_escalation_check":
        failures = event.get("consecutive_failures")
        threshold = event.get("threshold")
        elapsed = event.get("stalled_seconds")
        stall = event.get("stalled_threshold_seconds")
        if (
            type(failures) is int
            and type(threshold) is int
            and all(_bounded(v) for v in (failures, threshold, elapsed, stall))
            and threshold > 0
        ):
            data["thresholds_met"] = failures >= threshold and elapsed >= stall
        if type(event.get("should_push")) is bool:
            data["should_push"] = event["should_push"]
    return data


def count_runtime(counts, event):
    kind = event["kind"]
    if kind in RUNTIME_EVENTS or kind == "solver_cooldown_started":
        counts[kind] += 1
    if kind == "solver_cooldown_started" and _bounded(event.get("seconds")):
        counts["cooldowns_with_duration"] += 1
        counts["reported_cooldown_seconds"] += event["seconds"]
    if kind == "maintenance_page_release":
        counts["release_" + _release_reason(event.get("reason"))] += 1
        if event.get("rechecked") is True:
            counts["release_rechecked"] += 1
            if event.get("reason") == "close_acknowledged":
                counts["release_rechecked_closed"] += 1
    if kind in ("detail_auth_probe_unverified", "nas_auth_recovery"):
        evidence = runtime_evidence(event)
        if "reason" in evidence:
            prefix = (
                "detail_probe_"
                if kind == "detail_auth_probe_unverified"
                else "recovery_"
            )
            counts[prefix + evidence["reason"]] += 1
        if "action" in evidence:
            counts["nas_" + evidence["action"]] += 1
        if "error_type" in evidence:
            counts["recovery_" + evidence["reason"] + "_" + evidence["error_type"]] += 1
    if kind == "browser_tab_guard_unavailable" and event.get("timeout") is True:
        counts["guard_timeout"] += 1
    if kind == "pc1_manual_escalation_check" and event.get("thresholds_met") is True:
        counts["escalation_thresholds_met"] += 1
        if event.get("should_push") is False:
            counts["escalation_not_requested_at_threshold"] += 1


def record_failure_signal(attempt, event):
    """Called only for the open lifecycle in the matching container."""
    kind = event["kind"]
    if kind in GUARD_EVENTS:
        overlap = attempt.setdefault("guard_overlap", {})
        overlap[kind] = True
        if kind == "browser_tab_guard_unavailable" and event.get("timeout") is True:
            overlap["guard_timeout"] = True
    if kind != "local_solver_diagnostic":
        return
    phase = event["phase"]
    if phase in {"os_drag", "nc_retry_click", "nc_retry_restored", "verified"}:
        attempt.pop("last_page_probe", None)
        attempt.pop("final_verification", None)
    if phase == "slider_missing":
        attempt.pop("final_verification", None)
        attempt["last_page_probe"] = {
            "at": event["at"],
            **{
                key: event[key]
                for key in ("probe_failed", "login_required", "hard_block")
                if type(event.get(key)) is bool
            },
        }
    if phase == "verification":
        attempt["final_verification"] = {
            "at": event["at"],
            **{
                key: event[key]
                for key in ("success", "has_error", "error_widget", "error_text")
                if type(event.get(key)) is bool
            },
        }
    check = attempt.get("final_verification")
    if check and phase == "target_binding":
        if event.get("stage") != "post_drag" or "failure_seen" in check:
            attempt.pop("final_verification")
        else:
            binding = event.get("binding")
            check["binding"] = (
                binding if binding in ("match", "query_changed") else "other"
            )
    if check and phase == "challenge_failure":
        if "failure_seen" in check:
            attempt.pop("final_verification")
        else:
            check["failure_seen"] = True


def _page_evidence(attempt):
    check = attempt.get("final_verification", {})
    failure = attempt.get("last_challenge_failure", {})
    if (
        check.get("success") is not False
        or check.get("has_error") is not True
        or check.get("error_widget") is not True
        or check.get("error_text") is not True
        or check.get("failure_seen") is not True
        or failure.get("probe_failed") is not False
        or failure.get("ready_state") != "complete"
    ):
        return "insufficient_evidence"
    if check.get("binding") == "match" and failure.get("target_ready") is True:
        return "page_error_target_matched"
    if check.get("binding") == "query_changed" and failure.get("target_ready") is False:
        return "page_error_query_changed"
    return "page_error_binding_uncertain"


def failure_breakdown(rows):
    reasons: Counter[str] = Counter()
    scopes = {scope: Counter() for scope in ("seed", "detail", "unknown")}
    for scope, reason in rows:
        reasons[reason] += 1
        scopes[scope][reason] += 1
    return {
        "by_reason": dict(reasons),
        "by_scope": {scope: dict(counts) for scope, counts in scopes.items()},
    }


def failure_summary(attempts, runtime):
    failed = []
    exhausted: Counter[str] = Counter()
    cdp: Counter[str] = Counter()
    interrupted: Counter[str] = Counter()
    for attempt in attempts:
        if not attempt["completed"]:
            if "interruption" in attempt:
                interrupted[attempt["interruption"]] += 1
            continue
        if attempt["local_success"]:
            continue
        reason = attempt["failure_reason"] or "unknown"
        failed.append((attempt["scope"], reason))
        if reason == "challenge_retry_exhausted":
            exhausted[_page_evidence(attempt)] += 1
        if reason == "cdp_unavailable":
            if attempt.get("last_page_probe", {}).get("probe_failed") is True:
                cdp["probe_failed"] += 1
            cdp.update(attempt.get("guard_overlap", {}).keys())
    return {
        "completed_failures": len(failed),
        **failure_breakdown(failed),
        "retry_exhausted_evidence": dict(exhausted),
        "cdp_overlapping_signals": dict(cdp),
        "interrupted_without_end": dict(interrupted),
        "runtime_events": dict(runtime),
    }
