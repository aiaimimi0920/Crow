"""Offline collection must not turn old challenges into human interruptions."""

import sqlite3
from types import SimpleNamespace

import pytest

from src.collection_auth_demand import collection_workers_available
from src.collection_engine_restart import RestartMailbox
from src.nas_auth_recovery import NasAuthRecoveryCoordinator


@pytest.mark.parametrize(
    "age,allowed", [(0, True), (30, True), (31, False), (-1, False)]
)
def test_inspected_worker_lease_expires_without_shutdown_report(tmp_path, age, allowed):
    mailbox = RestartMailbox(tmp_path, now=lambda: 100)
    mailbox.poll()
    assert collection_workers_available(root=tmp_path, now=100 + age) is allowed


@pytest.mark.parametrize("renew,expected", [(True, True), (False, False)])
def test_lease_age_uses_time_after_reading_wal_snapshot(
    tmp_path, monkeypatch, renew, expected
):
    from src import collection_auth_demand as demand

    # A worker may renew after this check starts but before SQLite pins its snapshot.
    # Conversely a heartbeat that was barely valid at entry can expire during I/O.
    clock = SimpleNamespace(now=100.0)
    mailbox = RestartMailbox(tmp_path, now=lambda: clock.now)
    mailbox.poll()
    clock.now = 129.0

    def connect(*args, **kwargs):
        clock.now = 131.0
        if renew:
            mailbox.poll()
        return sqlite3.connect(*args, **kwargs)

    monkeypatch.setattr(demand, "time", SimpleNamespace(time=lambda: clock.now))
    monkeypatch.setattr(
        demand, "sqlite3", SimpleNamespace(connect=connect, Error=sqlite3.Error)
    )
    assert demand.collection_workers_available(root=tmp_path) is expected


def test_missing_database_is_not_created_or_treated_as_live(tmp_path):
    assert not collection_workers_available(root=tmp_path, now=100)
    assert not (tmp_path / "control").exists()


def test_lease_warnings_are_bounded_and_do_not_disclose_paths(
    tmp_path, monkeypatch, caplog
):
    from src import collection_auth_demand as demand

    monkeypatch.setattr(demand, "_last_warning", {})
    monkeypatch.setattr(demand, "monotonic", lambda: 0)
    root = tmp_path / "private-installation"
    for _ in range(3):
        assert not collection_workers_available(root=root)
    mailbox = RestartMailbox(root, now=lambda: 100)
    mailbox.poll()
    for now in (99, 131, float("nan"), 133):
        assert not collection_workers_available(root=root, now=now)
    monkeypatch.setattr(demand, "monotonic", lambda: 60)
    assert not collection_workers_available(root=root, now=134)
    assert caplog.messages == [
        f"collection_worker_lease_unavailable reason={reason}"
        for reason in ("read_error", "future", "expired", "invalid", "expired")
    ]


def test_unknown_database_fails_closed(tmp_path):
    path = tmp_path / "control" / "pc2-engine-restart.sqlite3"
    path.parent.mkdir()
    with sqlite3.connect(path):
        pass
    assert not collection_workers_available(root=tmp_path, now=100)


def manager(tmp_path, demand):
    return NasAuthRecoveryCoordinator(
        tmp_path / "recovery.json",
        stall_seconds=1,
        cooldown_seconds=0,
        automatic_auth_allowed=demand,
    )


def test_solver_heartbeat_and_old_pending_are_not_worker_evidence(tmp_path):
    recovery = manager(tmp_path, lambda: False)
    recovery.register_stage_auth_pc2(now=100)
    recovery.sample(10, 20, now=100)
    state = recovery.sample(10, 20, now=102)
    assert state["pc2_stage_auth_ready"]
    assert not state["automatic_auth_allowed"]
    assert state["active"] is None


@pytest.mark.parametrize("boundary", ["snapshot", "claim", "restart"])
def test_queued_recovery_invalidated_at_each_delivery_boundary(tmp_path, boundary):
    live = [True]
    recovery = manager(tmp_path, lambda: live[0])
    recovery.sample(10, 20, now=100)
    rid = recovery.sample(10, 20, now=102)["active"]["recovery_id"]
    live[0] = False
    if boundary == "restart":
        recovery = manager(tmp_path, lambda: live[0])
    if boundary == "claim":
        assert not recovery.claim("pc1", rid, "pc1", now=103)["ok"]
    state = recovery.snapshot(now=103)
    assert state["active"] is None
    assert state["last_result"]["reason"] == "collectors_unavailable"
    live[0] = True
    assert not recovery.claim("pc1", rid, "pc1", now=104)["ok"]
    assert recovery.sample(10, 20, now=104)["active"]["recovery_id"] != rid


def test_claimed_automatic_recovery_is_cancelled_but_manual_is_preserved(tmp_path):
    live = [True]
    recovery = manager(tmp_path, lambda: live[0])
    recovery.sample(10, 20, now=100)
    rid = recovery.sample(10, 20, now=102)["active"]["recovery_id"]
    assert recovery.claim("pc1", rid, "pc1", now=103)["ok"]
    live[0] = False
    assert recovery.snapshot(now=104)["active"] is None
    manual = recovery.request_manual("a" * 32, now=105)["recovery"]
    assert recovery.snapshot(now=106)["active"]["recovery_id"] == manual["recovery_id"]


def test_provider_failure_never_allows_automatic_auth(tmp_path):
    def unavailable():
        raise OSError("offline")

    recovery = manager(tmp_path, unavailable)
    recovery.sample(10, 20, now=100)
    assert recovery.sample(10, 20, now=102)["active"] is None


def test_production_host_requires_worker_evidence_but_keeps_auth_pause(
    monkeypatch, tmp_path
):
    from src import collection_runtime_config as config

    adapter = config.collection_adapter_from_env(default="taobao_judicial")
    live = [False]
    monkeypatch.setattr(config, "collection_workers_available", lambda: live[0])
    host = config.create_collection_host(
        data_root=tmp_path,
        repository=SimpleNamespace(adapter=adapter),
        adapter=adapter,
    )
    try:
        assert not host.NAS_AUTH_RECOVERY.snapshot()["automatic_auth_allowed"]
        live[0] = True
        host.RUNTIME.control.reason = "manual_required"
        assert host.NAS_AUTH_RECOVERY.snapshot()["automatic_auth_allowed"]
        host.RUNTIME.control.reason = "operator"
        assert not host.NAS_AUTH_RECOVERY.snapshot()["automatic_auth_allowed"]
    finally:
        host.executor.shutdown(wait=True)


def test_mailbox_uses_wal_so_concurrent_writer_does_not_starve_liveness_read(tmp_path):
    mailbox = RestartMailbox(tmp_path, now=lambda: 100)
    mailbox.poll()
    writer = sqlite3.connect(
        tmp_path / "control" / "pc2-engine-restart.sqlite3",
        isolation_level=None,
        timeout=5,
    )
    try:
        assert writer.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE controller SET heartbeat = 105 WHERE id = 1")
        # In WAL mode, an uncommitted write transaction must still allow readers to see
        # the last committed heartbeat (100) without failing closed with database locked.
        assert collection_workers_available(root=tmp_path, now=120) is True
        writer.execute("ROLLBACK")
    finally:
        writer.close()
