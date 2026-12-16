"""A later generation must not consume the previous PC1 handoff."""

import pytest

from src.nas_auth_recovery import NasAuthRecoveryCoordinator


def sample(manager, generation, now, scope="detail", *, paused=False, target="same"):
    return manager.sample(
        42,
        100,
        now=now,
        operator_paused=paused,
        blocked_scopes=(scope,),
        recovery_signal=f"{scope}_challenge_stalled",
        stage_context={
            "scope": scope,
            "challenge_id": generation,
            "target_url": target,
        },
    )


def pending(tmp_path, scope="detail", *, claimed=True):
    manager = NasAuthRecoveryCoordinator(
        tmp_path / "recovery.json", pc1_timeout_seconds=300, cooldown_seconds=1800
    )
    manager.register_stage_auth_pc2(now=100)
    first = sample(manager, "first", 101, scope)["active"]
    if claimed:
        assert manager.claim("pc1", first["recovery_id"], "pc1", now=102)["ok"]
    return manager, first["recovery_id"]


@pytest.mark.parametrize("scope", ["seed", "detail"])
@pytest.mark.parametrize("claimed", [True, False])
def test_stalled_successor_needs_new_claim_and_keeps_original_deadline(
    tmp_path, scope, claimed
):
    manager, old = pending(tmp_path, scope, claimed=claimed)
    state = sample(manager, "next", 155, scope)
    active = state["active"]
    new = active["recovery_id"]
    assert new != old
    assert active["scope"] == scope and active["challenge_id"] == "next"
    assert active["status"] == "requested"
    assert active["pc1_claimed_at_epoch"] is None and active["snapshot"] is None
    assert active["requested_at_epoch"] == 101
    assert state["last_result"]["reason"] == "challenge_changed"
    assert state["last_result"]["recovery_id"] == old
    assert not manager.snapshot_ready(old, sha256="a" * 64, cookie_count=1, now=156)[
        "ok"
    ]
    assert not manager.snapshot_ready(new, sha256="a" * 64, cookie_count=1, now=156)[
        "ok"
    ]
    assert manager.claim("pc1", new, "pc1", now=157)["ok"]
    assert sample(manager, "next", 158, scope)["active"]["recovery_id"] == new
    state = sample(manager, "later", 402, scope)
    assert state["active"] is None and state["cooldown_until_epoch"] == 2202
    assert state["last_result"]["reason"] == "pc1_claimed_timeout"


@pytest.mark.parametrize(
    "case",
    ["same", "other_scope", "no_peer", "missing", "paused", "published", "manual"],
)
def test_unrelated_or_committed_recovery_never_rotates(tmp_path, case):
    manager, old = pending(tmp_path)
    if case == "manual":
        old = manager.request_manual(
            "a" * 32, scope="detail", challenge_id="first", target_url="same", now=103
        )["recovery"]["recovery_id"]
    if case == "published":
        assert manager.snapshot_ready(old, sha256="a" * 64, cookie_count=1, now=104)[
            "ok"
        ]
    state = sample(
        manager,
        {"same": "first", "missing": ""}.get(case, "next"),
        225 if case == "no_peer" else 115,
        "seed" if case == "other_scope" else "detail",
        paused=case == "paused",
    )
    assert state["active"]["recovery_id"] == old
    assert state["active"]["challenge_id"] == "first"


def test_different_target_closes_stale_handoff_without_switching_page(tmp_path):
    manager, old = pending(tmp_path)
    state = sample(manager, "next", 155, target="different")
    assert state["active"] is None
    assert state["last_result"]["recovery_id"] == old
    assert state["last_result"]["reason"] == "challenge_changed"
    assert state["cooldown_until_epoch"] == 1955


def test_slow_pc1_result_cannot_extend_window_between_watchdog_samples(tmp_path):
    manager, _ = pending(tmp_path)
    new = sample(manager, "next", 155)["active"]["recovery_id"]
    assert manager.claim("pc1", new, "pc1", now=157)["ok"]
    reply = manager.snapshot_ready(new, sha256="a" * 64, cookie_count=1, now=401)
    assert not reply["ok"]
    state = manager.snapshot(now=402)
    assert state["active"] is None
    assert state["last_result"]["reason"] == "pc1_claimed_timeout"
