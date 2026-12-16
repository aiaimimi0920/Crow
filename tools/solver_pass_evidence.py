"""Compare confirmed outcomes by (scope, challenge), never by temporal proximity."""

import re

from tools.solver_failure_evidence import failure_breakdown
from tools.solver_recovery_probe import validate_recovery_sample


def _is_digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def _automatic_passes(attempts):
    return {
        (attempt["scope"], attempt["challenge_hash"])
        for attempt in attempts
        if attempt["automatic_local_success"]
        and attempt["auth_confirmed"]
        and attempt["scope"] in ("seed", "detail")
        and _is_digest(attempt.get("challenge_hash"))
        and _is_digest(attempt.get("target_hash"))
    }


def _observed_results(samples, window):
    """NAS exposes only last_result. A repeated poll is not another receipt."""
    results = {}
    failures = {}
    for sample in samples:
        receipt = validate_recovery_sample(sample, persisted=True)["receipt"]
        if receipt is None:
            continue
        if window and not window[0] <= receipt["finished_at_epoch"] <= window[1]:
            continue
        key = receipt["recovery_hash"]
        if results.setdefault(key, receipt) != receipt:
            raise ValueError("ConflictingRecoveryReceipt")
        if "failure" in sample:
            evidence = sample["failure"]
            if failures.setdefault(key, evidence) != evidence:
                raise ValueError("ConflictingRecoveryFailure")
    # A legacy row can coexist with a newer observation of the same receipt.
    # Missing evidence must never erase a known reason, or infer one by time.
    failed = []
    for key, receipt in results.items():
        if receipt["outcome"] == "failed":
            detail = failures.get(key, {})
            failed.append(
                (detail.get("scope", "unknown"), detail.get("reason", "not_recorded"))
            )
    return results, failed


def solver_outcome_summary(attempts, signals, samples, window):
    automatic = _automatic_passes(attempts)
    receipts, failed = _observed_results(samples, window)
    manual = {
        (row["scope"], row["challenge_hash"])
        for row in receipts.values()
        if row["outcome"] == "manual_pass"
    }
    conflicts = automatic & manual
    automatic -= conflicts
    manual -= conflicts
    counts = {
        "automatic_solver_passed": len(automatic),
        "manual_solver_passed": len(manual) if samples else None,
    }
    missing = len(signals - receipts.keys())
    observation = "unavailable"
    if samples:
        observation = "partial" if missing else "sampled"
    passes = {
        "unit": "scope_challenge",
        "by_scope": {
            scope: {
                "automatic": sum(stage == scope for stage, _ in automatic),
                "manual": sum(stage == scope for stage, _ in manual)
                if samples
                else None,
            }
            for scope in ("seed", "detail")
        },
        "conflicting_sources": len(conflicts),
        "other_recovery_successes": sum(
            row["outcome"] == "other_success" for row in receipts.values()
        )
        if samples
        else None,
        "manual_observation": observation,
        "recovery_sample_count": len(samples),
        "recovery_signals_without_terminal_sample": missing,
    }
    recoveries = None
    if samples:
        recoveries = {
            "unit": "recovery",
            "total": len(failed),
            **failure_breakdown(failed),
        }
    return counts, passes, recoveries
