"""Pass-source comparison uses confirmed challenge identities, never residuals."""

import json
from types import SimpleNamespace

import pytest

from src.nas_auth_recovery import NasAuthRecoveryCoordinator
from tools import solver_observation as monitor
from tools.solver_observation_evidence import summarize
from tools.solver_recovery_probe import project_recovery
from tools.test.test_solver_observation import event, payload, success
from tools.test.test_solver_observation_recovery import confirmation, recovery
from tools.test.test_solver_observation_runtime import fake_host  # noqa: F401


def sample(request="a" * 32, **changes):
    last = {
        "status": "succeeded",
        "trigger_reason": "desktop_manual_completion",
        "manual_request_id": request,
        "recovery_id": "auth-recovery-" + request,
        "scope": "detail",
        "challenge_id": "private-challenge",
        "target_url": "private-url",
        "snapshot_sha256": "private-fingerprint",
        "reason": "captured_count_advanced",
        "finished_at_epoch": 105,
        **changes,
    }
    data = {"ok": True, "auth_recovery": {"enabled": True, "last_result": last}}
    return {"receipt": project_recovery(data)}


def test_separate_pass_counts_are_idempotent_by_scope_and_challenge():
    rows = success() + [
        confirmation(),
        event("auth_complete_confirmed", 6, result=payload()),
    ]
    samples = [
        sample(),
        sample(),
        sample("b" * 32),
        sample("c" * 32, scope="seed", reason="seed_payload_verified"),
    ]
    report = summarize(rows, recovery_samples=samples)
    assert report["counts"]["automatic_solver_passed"] == 1
    assert report["counts"]["manual_solver_passed"] == 2
    assert report["counts"]["completed"] == 1
    assert report["solver_passes"]["by_scope"] == {
        "detail": {"automatic": 1, "manual": 1},
        "seed": {"automatic": 0, "manual": 1},
    }
    assert "private" not in json.dumps([samples, report])
    assert "a" * 32 not in json.dumps(samples)


def test_same_challenge_with_two_sources_is_neither_pass():
    report = summarize(
        success() + [confirmation()],
        recovery_samples=[sample(challenge_id="challenge-a")],
    )
    assert report["counts"]["automatic_local_success"] == 1
    assert report["counts"]["auth_confirmed"] == 1
    assert report["counts"]["automatic_solver_passed"] == 0
    assert report["counts"]["manual_solver_passed"] == 0
    assert report["solver_passes"]["conflicting_sources"] == 1


@pytest.mark.parametrize(
    "rows",
    [
        success(),
        success() + [confirmation(confirmed=False)],
        success() + [confirmation(source="operator", manual_auth_completed=True)],
        success() + [confirmation(scope="seed")],
        recovery() + [confirmation(manual_auth_completed=True)],
        success()
        + [
            confirmation(confirmed=False),
            event("auth_complete_retry_pending", 5, result=payload(confirmed=True)),
        ],
        [event("auth_complete_confirmed", 5, result=payload())],
    ],
)
def test_incomplete_or_recovery_only_evidence_is_not_a_pass(rows):
    report = summarize(rows)
    assert report["counts"]["automatic_solver_passed"] == 0
    assert report["counts"]["manual_solver_passed"] is None
    assert report["solver_passes"]["manual_observation"] == "unavailable"


@pytest.mark.parametrize(
    "changes",
    [
        {"manual_request_id": None},
        {"recovery_id": "different"},
        {"challenge_id": " "},
        {"scope": None},
        {"scope": "seed"},
        {"trigger_reason": "detail_challenge_stalled"},
        {"reason": "cookie_import_verified"},
        {"status": "failed"},
    ],
)
def test_only_explicit_terminal_scoped_handoffs_count(changes):
    row = sample(**changes)
    report = summarize([], recovery_samples=[row, row])
    assert report["counts"]["manual_solver_passed"] == 0
    assert report["solver_passes"]["other_recovery_successes"] == int(
        changes.get("status") != "failed"
    )


def test_recovery_signals_do_not_claim_success_and_expose_sample_gaps():
    rows = [
        event(
            "nas_auth_recovery",
            action="recovery_confirmed",
            recovery_id="auth-recovery-" + "a" * 32,
        ),
        event(
            "nas_auth_recovery", action="recovery_verifying", recovery_id="private-id"
        ),
    ]
    assert "private" not in json.dumps(rows)
    report = summarize(rows, recovery_samples=[sample()], window=(100, 110))
    assert report["solver_passes"]["recovery_signals_without_terminal_sample"] == 1
    assert report["solver_passes"]["manual_observation"] == "partial"
    assert report["counts"]["manual_solver_passed"] == 1
    for window in ((1, 100), (106, 120)):
        report = summarize(rows, recovery_samples=[sample()], window=window)
        assert report["counts"]["manual_solver_passed"] == 0
        assert report["solver_passes"]["recovery_signals_without_terminal_sample"] == 2


@pytest.mark.parametrize("scope", ["detail", "seed"])
def test_real_coordinator_terminal_receipt_required(tmp_path, scope):
    manager = NasAuthRecoveryCoordinator(tmp_path / "state.json")
    manager.sample(10, 5, now=100)
    result = manager.request_manual(
        "a" * 32,
        scope=scope,
        challenge_id="private-id",
        target_url="private-url",
        now=101,
    )
    key = result["recovery"]["recovery_id"]
    manager.claim("pc1", key, "pc1", now=102)
    manager.snapshot_ready(key, sha256="d" * 64, cookie_count=1, now=103)
    manager.claim("pc2", key, "pc2", now=104)
    manager.pc2_restarting(key, now=105)

    def observe():
        response = {"ok": True, "auth_recovery": manager.snapshot(now=108)}
        return project_recovery(response)

    assert observe() is None
    manager.accept_stage_result(
        {
            "scope": scope,
            "recovery_id": key,
            "snapshot_sha256": "d" * 64,
            "node_id": "pc2",
            "protocol_version": 2,
            "success": True,
            "target_url": "private-url",
            "probe_authenticated": True,
        },
        validate_and_clear=lambda _: None,
        captured_count=10,
        now=106,
    )
    if scope == "detail":
        assert observe() is None
        manager.sample(11, 5, now=107)
    receipt = observe()
    assert receipt["outcome"] == "manual_pass" and receipt["scope"] == scope
    assert "private" not in json.dumps(receipt)


@pytest.mark.parametrize("mode", ["valid", "failed", "foreign", "bad_hash"])
def test_monitor_persists_only_safe_receipts_and_replays(fake_host, monkeypatch, mode):  # noqa: F811
    args, calls, clock, _, original = fake_host
    receipt = sample(finished_at_epoch=clock[0])["receipt"]
    if mode == "foreign":
        receipt["cookie"] = "private"
    if mode == "bad_hash":
        receipt["challenge_hash"] = "private"

    def docker(*parts, **options):
        if parts[-1] == monitor.RECOVERY_PROBE:
            calls.append(parts)
            if mode == "failed":
                raise OSError("private")
            return SimpleNamespace(stdout=json.dumps({"receipt": receipt}))
        return original(*parts, **options)

    monkeypatch.setattr(monitor, "docker", docker)
    monitor.observe(args)
    before = len(calls)
    monitor.observe(args)
    assert len(calls) == before
    report = json.loads((args.output / "report.json").read_text())
    assert report["logs_read_through_deadline"]
    if mode == "valid":
        assert report["counts"]["manual_solver_passed"] == 1
        assert report["solver_passes"]["recovery_sample_count"] == 2
        assert not report["coverage_issues"]
    else:
        assert report["counts"]["manual_solver_passed"] is None
        assert {i["kind"] for i in report["coverage_issues"]} == {
            "recovery_read_failed"
        }
    for path in args.output.glob("*.json*"):
        assert "private" not in path.read_text(encoding="utf-8")
