"""Separate local call failures from sampled handoff failures. No live I/O."""

import json
from types import SimpleNamespace

import pytest

from tools import solver_observation as monitor
from tools import solver_recovery_probe as probe
from tools.solver_observation_evidence import summarize
from tools.test.test_solver_observation import event, success
from tools.test.test_solver_observation_failures import end


def failed_sample(**changes):
    last = {
        "status": "failed",
        "recovery_id": "private-recovery",
        "finished_at_epoch": 105,
        "scope": "seed",
        "reason": "collectors_unavailable",
        "challenge_id": "private-challenge",
        "target_url": "private-url",
        **changes,
    }
    return probe.project_recovery_sample(
        {"ok": True, "auth_recovery": {"enabled": True, "last_result": last}}
    )


def test_scope_breakdown_counts_only_completed_failed_calls():
    seed = event("local_solver_start", target_url="https://sf.taobao.com/")
    rows = [
        seed,
        end(),
        end(),
        success()[0],
        end("execution_unavailable"),
        dict(seed, scope=["private"]),
        end("challenge_loading"),
        *success(),
        seed,
    ]
    report = summarize(rows)
    assert report["failure_summary"]["by_scope"] == {
        "seed": {"challenge_retry_exhausted": 1},
        "detail": {"execution_unavailable": 1},
        "unknown": {"challenge_loading": 1},
    }
    assert report["failure_summary"]["completed_failures"] == 3
    assert report["counts"]["incomplete"] == 1
    assert report["counts"]["local_success"] == 1
    assert report["recovery_failures"] is None
    assert "private" not in json.dumps(report)


def test_observed_failures_deduplicate_across_upgrade_and_respect_window():
    first = failed_sample()
    legacy = {"receipt": first["receipt"]}
    older = {"receipt": failed_sample(recovery_id="older")["receipt"]}
    timeout = failed_sample(
        scope="detail", reason="pc1_claimed_timeout", recovery_id="another"
    )
    outside = failed_sample(recovery_id="outside", finished_at_epoch=99)
    samples = [legacy, first, first, legacy, timeout, outside, older, older]
    report = summarize([], recovery_samples=samples, window=(100, 110))
    assert report["recovery_failures"] == {
        "unit": "recovery",
        "total": 3,
        "by_reason": {
            "collectors_unavailable": 1,
            "pc1_claimed_timeout": 1,
            "not_recorded": 1,
        },
        "by_scope": {
            "seed": {"collectors_unavailable": 1},
            "detail": {"pc1_claimed_timeout": 1},
            "unknown": {"not_recorded": 1},
        },
    }
    assert report["failure_summary"]["completed_failures"] == 0
    assert report["counts"]["manual_solver_passed"] == 0
    assert report["counts"]["automatic_solver_passed"] == 0
    assert "private" not in json.dumps([samples, report])
    empty = summarize([], recovery_samples=[{"receipt": None}])
    assert empty["recovery_failures"]["total"] == 0


def test_conflicting_failure_metadata_is_not_silently_overwritten():
    with pytest.raises(ValueError, match="ConflictingRecovery"):
        summarize([], recovery_samples=[failed_sample(), failed_sample(scope="detail")])
    with pytest.raises(ValueError, match="ConflictingRecovery"):
        summarize(
            [], recovery_samples=[failed_sample(), failed_sample(finished_at_epoch=106)]
        )


@pytest.mark.parametrize("bad", ["private", [], {}, None, False])
def test_unknown_failure_fields_never_enter_report_and_replay_is_strict(bad):
    sample = failed_sample(reason=bad, scope=bad)
    assert sample["failure"] == {"reason": "other", "scope": "unknown"}
    assert "private" not in json.dumps(sample)
    sample["failure"]["reason"] = bad
    with pytest.raises(ValueError):
        summarize([], recovery_samples=[sample])


def test_subprocess_filters_unknown_fields_and_persists_compatible_receipt(
    tmp_path, monkeypatch
):
    good = failed_sample()
    replies = iter(
        [
            good,
            failed_sample(finished_at_epoch=99),
            dict(good, token="private"),
            dict(good, failure=dict(good["failure"], token="private")),
            dict(good, receipt=None),
            dict(good, receipt=dict(good["receipt"], outcome="other_success")),
        ]
    )
    monkeypatch.setattr(
        monitor,
        "docker",
        lambda *a, **k: SimpleNamespace(stdout=json.dumps(next(replies))),
    )
    rows, issues = [], []
    for _ in range(6):
        monitor.sample_recovery(
            tmp_path, {"start_epoch": 100, "end_epoch": 110}, "pc2", rows, issues
        )
    assert len(issues) == 4 and len(rows) == 2
    assert all(item["kind"] == "recovery_read_failed" for item in issues)
    assert rows[0]["failure"] == good["failure"]
    assert set(rows[0]["receipt"]) == {"recovery_hash", "finished_at_epoch", "outcome"}
    assert rows[1]["receipt"] is None and "failure" not in rows[1]
    persisted = monitor.load_rows(tmp_path / "recovery.jsonl")
    assert summarize([], recovery_samples=persisted)["recovery_failures"]["total"] == 1
    assert "private" not in json.dumps([persisted, issues])
