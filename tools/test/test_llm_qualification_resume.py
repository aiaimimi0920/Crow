"""An interrupted qualification pass must eventually reach the last fallback."""

import time

import pytest

from tools.test.test_llm_qualification_pool import Response, make_pool


@pytest.fixture
def workers(tmp_path, monkeypatch):
    now = [100_000.0]
    monkeypatch.setattr(time, "time", lambda: now[0])
    calls = []
    down = {"first": 503, "second": 503}

    def worker(names=("first", "second", "third")):
        pool = make_pool(tmp_path, dict.fromkeys(names, 5))
        original = pool.session.post

        def post(*args, **kwargs):
            name = kwargs["json"]["model"]
            calls.append(name)
            if name not in down:
                return original(*args, **kwargs)
            response = Response({})
            response.status_code = down[name]
            return response

        pool.session.post = post
        return pool

    return worker, now, calls, down


def test_resume_after_two_outages_without_shortening_cooldowns(workers):
    worker, now, calls, down = workers
    for expected in ("first", "second"):
        pool = worker()
        assert pool.ensure() == []
        assert calls[-1] == expected
        assert pool.store.snapshot()["models"][expected]["score"] is None
        now[0] += 599
        assert worker().ensure() == []
        now[0] += 1
    assert calls == ["first", "second"]
    peer = worker()
    assert peer.ensure() == ["third"]
    assert calls[2:] == ["third"] * 5
    assert not peer.store.snapshot()["scan_complete"]
    assert "scan_resume" not in peer.store.snapshot()
    assert peer.chat("fixture") == "production"
    assert calls[-1] == "third"
    down.clear()
    now[0] += 901
    assert worker().ensure() == ["first", "second", "third"]
    assert worker().chat("fixture") == "production"
    assert calls[-1] == "first"


@pytest.mark.parametrize("status", [401, 403, 429])
def test_account_rejection_never_advances_scan(workers, status):
    worker, now, calls, down = workers
    down["first"] = status
    assert worker().ensure() == []
    now[0] += 3601
    down.clear()
    assert worker().ensure() == ["first", "second", "third"]
    assert calls[1:6] == ["first"] * 5


def test_reordered_configuration_invalidates_continuation(workers):
    worker, now, calls, down = workers
    assert worker().ensure() == []
    now[0] += 901
    down.clear()
    assert worker(("first", "third", "second")).ensure() == ["first", "third", "second"]
    assert calls[1:6] == ["first"] * 5


def test_expired_owner_cannot_publish_or_clear_another_workers_progress(workers):
    worker, now, _, _ = workers
    first, second = worker(), worker()
    names = first.allowed_models()
    assert first.store.claim()
    now[0] += 601
    assert second.store.claim()
    second.store.finish(0, resume_after=(names, "second"))
    first.store.finish(0, resume_after=(names, "first"))
    assert first.store.snapshot()["scan_resume"]["after"] == "second"
