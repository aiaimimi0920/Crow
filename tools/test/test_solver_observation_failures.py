"""Replay only synthetic allowlisted evidence. No live solver or browser."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tools.solver_observation_evidence import project_line, summarize
from tools.test.test_solver_observation import event, success


def test_observer_cli_starts_without_browser_or_site_packages():
    result = subprocess.run(
        [sys.executable, "-B", "-E", "-S", "-m", "tools.solver_observation", "--help"],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        timeout=15,
        check=True,
    )
    assert b"--container" in result.stdout


def diagnostic(phase, **data):
    return event("local_solver_diagnostic", 1, phase=phase, **data)


def end(reason="challenge_retry_exhausted"):
    return event("local_solver_end", 3, success=False, failure_reason=reason)


def page_error(binding="match", ready=True):
    return [
        diagnostic(
            "verification",
            success=False,
            error_text=True,
            error_widget=True,
            has_error=True,
        ),
        diagnostic("target_binding", stage="post_drag", binding=binding),
        diagnostic(
            "challenge_failure",
            ready_state="complete",
            target_ready=ready,
            probe_failed=False,
            code_kind="opaque",
        ),
    ]


def test_counts_one_final_page_observation_per_failed_call_not_per_event():
    start = success()[0]
    rows = [start, *page_error(), diagnostic("nc_retry_click"), *page_error(), end()]
    rows += [start, *page_error("query_changed", False), end()]
    rows += [start, *page_error("query_changed"), end()]
    rows += [start, *page_error(), event("local_solver_end", 3, success=True)]
    report = summarize(rows)
    summary = report["failure_summary"]
    assert summary["completed_failures"] == 3
    assert summary["by_reason"] == {"challenge_retry_exhausted": 3}
    assert summary["retry_exhausted_evidence"] == {
        "page_error_query_changed": 1,
        "page_error_target_matched": 1,
        "page_error_binding_uncertain": 1,
    }
    assert report["counts"]["local_success"] == 1
    assert report["counts"]["automatic_local_success"] == 0


@pytest.mark.parametrize(
    "phase",
    ["os_drag", "nc_retry_click", "verification", "slider_missing", "verified"],
)
def test_previous_error_does_not_explain_a_later_unobserved_result(phase):
    rows = [success()[0], *page_error(), diagnostic(phase), end()]
    assert summarize(rows)["failure_summary"]["retry_exhausted_evidence"] == {
        "insufficient_evidence": 1
    }


@pytest.mark.parametrize("bad", [None, 1, "private", [], {}])
def test_readback_rejects_non_boolean_or_untrusted_fields(bad):
    signals = page_error()
    signals[0]["error_widget"] = bad
    signals[1]["binding"] = bad
    signals[2]["probe_failed"] = bad
    final = end()
    final["failure_reason"] = "private"
    report = summarize([success()[0], *signals, final])
    assert "private" not in json.dumps(report)
    assert report["failure_summary"]["by_reason"] == {"other": 1}
    assert "error_widget" not in report["attempts"][0]["final_verification"]


def test_cdp_failure_overlap_is_bounded_and_not_a_count_of_failed_calls():
    start = success()[0]
    timeout = event("browser_tab_guard_unavailable", 1, error_type="TimeoutError")
    overflow = event("browser_tab_overflow", 1)
    other = dict(overflow, container_id="foreign")
    rows = [
        start,
        timeout,
        timeout,
        other,
        diagnostic("slider_missing", probe_failed=True),
        end("cdp_unavailable"),
        overflow,
        start,
        overflow,
        end("cdp_unavailable"),
        event("browser_tab_overflow_restart", 5),
    ]
    report = summarize(rows)
    summary = report["failure_summary"]
    assert summary["completed_failures"] == 2
    assert summary["cdp_overlapping_signals"] == {
        "probe_failed": 1,
        "browser_tab_guard_unavailable": 1,
        "guard_timeout": 1,
        "browser_tab_overflow": 1,
    }
    assert summary["runtime_events"]["browser_tab_overflow_restart"] == 1
    assert summary["runtime_events"]["guard_timeout"] == 2
    assert "browser_tab_overflow" not in report["attempts"][0]["guard_overlap"]


@pytest.mark.parametrize(
    "kind",
    [
        "local_solver_error",
        "local_solver_execution_timeout",
        "local_solver_process_error",
        "local_solver_process_no_result",
        "local_solver_boot",
    ],
)
def test_terminal_interruptions_are_neither_lost_nor_fabricated_ends(kind):
    stop = event(kind, 1, error="private", traceback="private")
    rows = [success()[0], stop, stop, end(), *success(), stop]
    report = summarize(rows)
    assert report["counts"]["incomplete"] == 1
    assert report["counts"]["automatic_local_success"] == 1
    summary = report["failure_summary"]
    assert summary["completed_failures"] == 0
    assert summary["interrupted_without_end"] == {kind: 1}
    assert "private" not in json.dumps([rows, report])


def test_start_error_and_foreign_error_cannot_end_another_call():
    start_error = event("local_solver_process_start_error", error="private")
    foreign = dict(event("local_solver_error", 1), container_id="other")
    report = summarize([start_error, success()[0], foreign, end("manual_required")])
    assert report["failure_summary"]["by_reason"] == {"manual_required": 1}
    assert report["counts"]["started"] == 1
    assert "private" not in json.dumps(start_error)


@pytest.mark.parametrize("value", [None, 0, "false", [], {}])
def test_malformed_end_is_not_an_observed_failure(value):
    rows = [success()[0], event("local_solver_end", 1, success=value), end()]
    report = summarize(rows)
    assert report["counts"]["completed"] == 0
    assert report["failure_summary"]["interrupted_without_end"] == {"invalid_end": 1}


def test_control_events_are_separate_from_failures_and_get_rechecked():
    check = {
        "consecutive_failures": 10,
        "threshold": 10,
        "stalled_seconds": 180.0,
        "stalled_threshold_seconds": 180,
        "should_push": False,
        "token": "private",
    }
    kind = "pc1_manual_escalation_check"
    rows = [
        event(kind, **check),
        event(kind, **dict(check, threshold=True)),
        event(kind, **dict(check, stalled_seconds=float("inf"))),
        event(kind, **dict(check, stalled_seconds=179)),
        event("solver_cooldown_started", seconds=1800),
        event("solver_cooldown_started", seconds=True),
        event("maintenance_page_release", reason="identity_changed", url="private"),
        event("maintenance_page_release", reason="private"),
    ]
    assert "private" not in json.dumps(rows)
    rows[-1]["reason"] = ["private"]
    summary = summarize(rows)["failure_summary"]
    assert summary["completed_failures"] == 0
    assert summary["runtime_events"] == {
        kind: 4,
        "escalation_thresholds_met": 1,
        "escalation_not_requested_at_threshold": 1,
        "solver_cooldown_started": 2,
        "cooldowns_with_duration": 1,
        "reported_cooldown_seconds": 1800,
        "maintenance_page_release": 2,
        "release_identity_changed": 1,
        "release_other": 1,
    }


def test_malformed_nested_log_does_not_block_the_batch():
    line = "2026-10-06T12:00:00Z " + "[" * 10000 + "]" * 10000
    assert project_line(line, "container") is None


def test_control_unavailable_reports_request_stage_without_raw_errors():
    def control(reason, error_type):
        return event(
            "nas_auth_recovery",
            action="control_unavailable",
            reason=reason,
            error_type=error_type,
            error="private",
        )

    rows = [
        control("status_request_failed", "HTTPError"),
        control("heartbeat_request_failed", "ReadTimeout"),
        control("status_request_failed", "private"),
        control("status_invalid", "HTTPError"),
        control("heartbeat_rejected", None),
        control(["private"], ["private"]),
    ]
    assert "private" not in json.dumps(rows)
    rows[2]["error_type"] = ["private"]  # Revalidate persisted evidence on replay.
    summary = summarize(rows)["failure_summary"]
    assert not summary["completed_failures"]
    assert summary["runtime_events"] == {
        "nas_auth_recovery": 6,
        "nas_control_unavailable": 6,
        "recovery_status_request_failed": 2,
        "recovery_status_request_failed_HTTPError": 1,
        "recovery_heartbeat_request_failed": 1,
        "recovery_heartbeat_request_failed_ReadTimeout": 1,
        "recovery_status_invalid": 1,
        "recovery_heartbeat_rejected": 1,
    }


def test_failed_polls_and_waits_do_not_invent_or_interrupt_attempts():
    kinds = (
        "status_error",
        "loop_error",
        "local_solver_heartbeat_write_error",
        "local_solver_execution_blocked",
        "waiting_for_manual_auth",
        "solver_cooldown_active",
    )
    rows = [
        event(kind, error="private", traceback="private", challenge_id="private")
        for kind in kinds
    ]
    assert "private" not in json.dumps(rows)
    report = summarize([*rows, success()[0], *rows, end()])
    assert report["counts"]["started"] == report["counts"]["completed"] == 1
    assert report["failure_summary"]["runtime_events"] == dict.fromkeys(kinds, 2)


def test_resource_recheck_and_stage_rejection_are_not_solver_failures():
    rows = [
        event("maintenance_page_release_waiting", scope="detail", url="private"),
        event("maintenance_page_release", reason="close_acknowledged", rechecked=True),
        event("maintenance_page_release", reason="close_acknowledged", rechecked=1),
        event("detail_auth_probe_unverified", reason="http_server_error"),
        event("detail_auth_probe_unverified", reason="private"),
        event(
            "nas_auth_recovery", action="recovery_failed", reason="stage_probe_failed"
        ),
        event("nas_auth_recovery", action="private", recovery_id="private"),
    ]
    assert "private" not in json.dumps(rows)
    rows[-1].update(action=["private"], reason="private")
    summary = summarize(rows)["failure_summary"]
    assert not summary["completed_failures"]
    assert summary["runtime_events"] == {
        "maintenance_page_release_waiting": 1,
        "maintenance_page_release": 2,
        "release_close_acknowledged": 2,
        "release_rechecked": 1,
        "release_rechecked_closed": 1,
        "detail_auth_probe_unverified": 2,
        "detail_probe_http_server_error": 1,
        "nas_auth_recovery": 2,
        "nas_recovery_failed": 1,
        "recovery_stage_probe_failed": 1,
    }
