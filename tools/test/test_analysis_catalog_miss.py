"""Only a successful catalog scan can authorize skipping short preflight retries."""

import json
import time
from dataclasses import replace
from unittest.mock import Mock

import pytest

from src import llm_openai_compatible, llm_qualification_pool
from src.llm_preflight_probe import preflight_llm_backend
from src.llm_qualification_runtime import QualificationCancelled
from tools import detail_worker, worker_lifecycle
from tools.test.test_analysis_pool_cooldown import worker_config
from tools.test.test_llm_qualification_pool import Response, make_pool


@pytest.fixture
def absent(tmp_path, monkeypatch):
    now = [100_000.0]
    monkeypatch.setattr(time, "time", lambda: now[0])
    allowed = ["private-primary", "private-secondary"]
    first = make_pool(tmp_path, {"private-primary-1214": 5}, models=allowed)
    assert first.ensure() == []
    assert not first.session.calls
    peer = make_pool(tmp_path, {"private-secondary": 4}, models=allowed.copy())
    monkeypatch.setattr(
        llm_openai_compatible, "_get_openai_compatible_config", lambda: peer.config
    )
    monkeypatch.setattr(llm_qualification_pool, "pool_enabled", lambda: True)
    monkeypatch.setattr(
        llm_qualification_pool, "QualifiedModelPool", lambda *a, **k: peer
    )
    return peer, now


def test_shared_miss_expires_and_restored_route_still_requires_five_cases(absent):
    peer, now = absent
    before = peer.store.snapshot()
    assert "private-" not in json.dumps(before)
    assert not before.get("cooldown_until")
    assert not before["models"]
    now[0] += 19.75
    assert peer.refresh_with_cooldown() == ([], 0)
    result = preflight_llm_backend(check_chat=True)
    assert result["chat_status_code"] == 503
    assert result["reason"] == "model_catalog_no_match"
    assert result["pool_retry_after_seconds"] == 101
    assert peer.store.snapshot() == before
    assert not peer.session.calls
    now[0] = before["next_scan"]
    assert peer.ensure() == ["private-secondary"]
    assert peer.session.calls == ["private-secondary"] * 5
    assert "catalog_miss" not in peer.store.snapshot()
    assert peer.refresh_status() == (["private-secondary"], None, 0)


def test_worker_skips_short_retries_and_claims_but_keeps_cancellable_wait(
    absent, tmp_path, monkeypatch
):
    peer, _ = absent
    peer.discover = Mock(side_effect=AssertionError("unexpected scan"))
    repo = Mock()
    repo.release_seed_detail_worker_leases.return_value = {}
    repo.seed_queue_counts.return_value = {}
    events = []
    wait = Mock()
    monkeypatch.setattr(worker_lifecycle, "wait", wait)
    monkeypatch.setattr(time, "sleep", lambda *_: pytest.fail("short retry"))
    detail_worker.run_detail_worker_loop(
        replace(worker_config(tmp_path), max_runs=2),
        repository=repo,
        runtime_context_factory=lambda: (None, {}),
        progress_emit_func=events.append,
    )
    wait.assert_called_once_with(120)
    assert events[0]["preflight_summary"]["reason"] == "model_catalog_no_match"
    assert "private-" not in json.dumps(events[0]["preflight_summary"])
    assert events[0]["claimed_items"] == 0
    assert events[1]["sleep_seconds"] == 120
    repo.claim_seed_raw_detail_item.assert_not_called()
    peer.discover.assert_not_called()


def test_other_candidates_do_not_inherit_miss_and_account_cooldown_wins(absent):
    peer, _ = absent
    peer.config["models"].append("new")
    assert peer.refresh_status() == ([], None, 0)
    peer.config["models"].pop()
    peer.store.cool_down(600)
    assert peer.refresh_status() == ([], "model_pool_cooldown", 600)


def test_lease_and_old_or_malformed_state_are_not_catalog_evidence(absent):
    peer, now = absent
    peer.store.change(lambda s: s.update(lease_until=now[0] + 60))
    assert peer.refresh_status() == ([], None, 0)
    peer.store.change(lambda s: s.update(lease_until=0, catalog_miss={"until": "120"}))
    assert peer.refresh_status() == ([], None, 0)
    peer.store.change(lambda s: s.pop("catalog_miss"))
    assert peer.refresh_status() == ([], None, 0)


def test_bad_catalog_or_cancelled_scan_never_publishes_miss(tmp_path):
    pool = make_pool(tmp_path, {})
    pool.session.get = lambda *a, **kw: Response({"data": [{"id": None}]})
    assert pool.ensure() == []
    assert "catalog_miss" not in pool.store.snapshot()
    cancelled = make_pool(tmp_path, {}, api_key="other")

    def stop():
        cancelled.cancel_event.set()
        return []

    cancelled.discover = stop
    with pytest.raises(QualificationCancelled):
        cancelled.ensure()
    assert "catalog_miss" not in cancelled.store.snapshot()


@pytest.mark.parametrize("seconds", [0, -1, 121, True, "120", None, 1.2])
def test_only_bounded_miss_waits_are_accepted(absent, seconds):
    preflight = preflight_llm_backend(check_chat=True)
    preflight["pool_retry_after_seconds"] = seconds
    assert detail_worker._llm_pool_wait_seconds(preflight) == 0
