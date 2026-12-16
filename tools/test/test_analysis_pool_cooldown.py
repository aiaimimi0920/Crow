"""Multi-worker cooldown must not turn a disabled route into repeated scans."""

import time
from dataclasses import replace
from unittest.mock import Mock

import pytest

from src import llm_openai_compatible, llm_qualification_pool
from src.llm_model_selector import LLMBackendUnavailableError
from src.llm_preflight_probe import preflight_llm_backend
from tools import detail_worker, worker_lifecycle
from tools.test.test_llm_qualification_pool import Response, make_pool


@pytest.fixture
def cooling(tmp_path, monkeypatch):
    now = [100_000.0]
    monkeypatch.setattr(time, "time", lambda: now[0])
    first = make_pool(tmp_path, {"primary": 5})
    assert first.ensure() == ["primary"]
    error = Response({})
    error.status_code = 524
    first.session.post = Mock(return_value=error)
    with pytest.raises(LLMBackendUnavailableError):
        first.chat("fixture")
    first.session.post.assert_called_once()
    # The old scan timer is due but the business failure still blocks this model.
    now[0] += 121.25
    peer = make_pool(tmp_path, {"primary": 5})
    peer.discover = Mock(side_effect=AssertionError("unnecessary catalog request"))
    monkeypatch.setattr(
        llm_openai_compatible, "_get_openai_compatible_config", lambda: peer.config
    )
    monkeypatch.setattr(llm_qualification_pool, "pool_enabled", lambda: True)
    monkeypatch.setattr(
        llm_qualification_pool, "QualifiedModelPool", lambda *a, **k: peer
    )
    return peer, now


def worker_config(tmp_path):
    return detail_worker.DetailWorkerConfig(
        output_dir=tmp_path,
        cdp_endpoint="",
        target_success=1,
        max_attempts=1,
        worker_id="analysis-cooldown",
        do_risk=False,
        analysis_only=True,
        llm_preflight_enabled=True,
        llm_preflight_attempts=3,
        loop_interval_seconds=30,
    )


def test_all_configured_routes_cooling_skip_scan_then_resume(cooling):
    peer, now = cooling
    before = peer.store.snapshot()
    assert peer.ensure() == []
    assert peer.refresh_in_background() == []
    result = preflight_llm_backend(check_chat=True)
    assert result["reason"] == "model_pool_cooldown"
    assert result["pool_retry_after_seconds"] == 779
    assert result["chat_status_code"] == 503
    assert peer.store.snapshot() == before
    now[0] = before["models"]["primary"]["blocked_until"]
    assert preflight_llm_backend(check_chat=True)["qualified_models"] == ["primary"]
    peer.discover.assert_not_called()
    assert not peer.session.calls


def test_analysis_cooldown_yields_to_cancellable_wait_without_claim(
    cooling, tmp_path, monkeypatch
):
    peer, _ = cooling
    config = replace(worker_config(tmp_path), max_runs=2)
    repo = Mock()
    repo.release_seed_detail_worker_leases.return_value = {}
    repo.seed_queue_counts.return_value = {}
    events = []
    wait = Mock()
    monkeypatch.setattr(worker_lifecycle, "wait", wait)
    monkeypatch.setattr(time, "sleep", lambda *_: pytest.fail("short retry"))
    result = detail_worker.run_detail_worker_loop(
        config,
        repository=repo,
        runtime_context_factory=lambda: (None, {}),
        progress_emit_func=events.append,
    )
    wait.assert_called_once_with(779)
    assert result["runs"] == 2
    assert events[0]["preflight_summary"]["reason"] == "model_pool_cooldown"
    assert events[0]["claimed_items"] == events[0]["attempts"] == 0
    assert events[1]["sleep_seconds"] == 779
    assert events[2]["status_poll_count"] == 0
    repo.claim_seed_raw_detail_item.assert_not_called()
    peer.discover.assert_not_called()


def test_new_candidate_and_ready_fallback_are_not_delayed(cooling):
    peer, _ = cooling
    peer.config["models"].append("fallback")
    peer.session.models["fallback"] = 5
    peer.discover = Mock(return_value=["primary", "fallback"])
    assert peer.ensure() == ["fallback"]
    assert peer.session.calls == ["fallback"] * 5
    result = preflight_llm_backend(check_chat=True)
    assert result["qualified_models"] == ["fallback"]
    assert "pool_retry_after_seconds" not in result


def test_earliest_candidate_and_longer_account_deadline(cooling):
    peer, now = cooling
    peer.config["models"].append("second")
    peer.store.change(
        lambda s: s["models"].update(
            second={"blocked_until": now[0] + 81, "checked_at": now[0], "score": 5}
        )
    )
    assert preflight_llm_backend(check_chat=True)["pool_retry_after_seconds"] == 81
    peer.store.cool_down(7200)
    assert preflight_llm_backend(check_chat=True)["pool_retry_after_seconds"] == 900
    assert peer.store.snapshot()["cooldown_until"] == now[0] + 7200


@pytest.mark.parametrize("value", [None, True, -1, 0, "750", 1.5, 901])
def test_missing_or_malformed_cooldown_does_not_extend_wait(tmp_path, value):
    result = {
        "decision": "detail_worker_llm_unavailable",
        "llm_preflight": {
            "enabled": True,
            "model_pool": "exhausted_or_probing",
            "chat_status_code": 503,
            "reason": "model_pool_cooldown",
            "pool_retry_after_seconds": value,
        },
    }
    assert (
        detail_worker._detail_batch_sleep_seconds(worker_config(tmp_path), result) == 30
    )


def test_cooldown_never_shortens_operator_interval_or_changes_detail(cooling, tmp_path):
    result = {
        "decision": "detail_worker_llm_unavailable",
        "llm_preflight": preflight_llm_backend(check_chat=True),
    }
    config = worker_config(tmp_path)
    assert (
        detail_worker._detail_batch_sleep_seconds(
            replace(config, analysis_only=False), result
        )
        == 30
    )
    assert (
        detail_worker._detail_batch_sleep_seconds(
            replace(config, loop_interval_seconds=950), result
        )
        == 950
    )
