"""NAS recovery polling remains authoritative between capability heartbeats."""

from unittest.mock import Mock

import pytest
from requests.exceptions import ReadTimeout

from tools import pc2_auth_recovery as recovery


@pytest.fixture
def client(tmp_path):
    token = tmp_path / "token"
    token.write_text("test-recovery-token", encoding="utf-8")
    marker = tmp_path / "marker.json"
    get = Mock(return_value={"ok": True, "auth_recovery": {"active": None}})
    post = Mock(return_value={"ok": True})

    def poll(**kwargs):
        return recovery.process_nas_auth_recovery_once(
            "https://fixture.invalid/api",
            "http://browser:9224",
            "pc2",
            tmp_path / "snapshot",
            marker,
            token,
            fetcher=get,
            poster=post,
            **kwargs,
        )

    return poll, get, post, token, marker


def test_heartbeat_cadence_does_not_cache_recovery_status(client, monkeypatch):
    poll, get, post, token, _ = client
    clock = Mock(return_value=100.0)
    monkeypatch.setattr(recovery.time, "monotonic", clock)
    heartbeat = recovery.RecoveryHeartbeat()
    assert poll(heartbeat=heartbeat) == {"action": "idle"}
    clock.return_value = 105.0
    get.return_value = {
        "ok": True,
        "auth_recovery": {"active": {"recovery_id": "r1", "status": "verifying"}},
    }
    assert poll(heartbeat=heartbeat)["action"] == "waiting_for_collection_progress"
    assert post.call_count == 1
    clock.return_value = 135.0
    poll(heartbeat=heartbeat)
    assert post.call_count == 2
    clock.return_value = 140.0
    token.write_text("rotated-recovery-token", encoding="utf-8")
    poll(heartbeat=heartbeat)
    assert post.call_count == 3
    assert get.call_count == 4


def test_heartbeat_timeout_does_not_create_a_lease(client):
    poll, get, post, _, marker = client
    marker.write_text("receipt", encoding="utf-8")
    post.side_effect = [ReadTimeout("private request details"), {"ok": True}]
    heartbeat = recovery.RecoveryHeartbeat()
    result = poll(heartbeat=heartbeat)
    assert result == {
        "action": "control_unavailable",
        "reason": "heartbeat_request_failed",
        "error_type": "ReadTimeout",
    }
    get.assert_not_called()
    assert marker.read_text(encoding="utf-8") == "receipt"
    assert poll(heartbeat=heartbeat) == {"action": "idle"}
    assert post.call_count == 2
    assert not marker.exists()


@pytest.mark.parametrize(
    "payload",
    [
        {"ok": False, "auth_recovery": {"active": None}},
        {"ok": True, "auth_recovery": {}},
        {"ok": True, "auth_recovery": {"active": []}},
        {"ok": True, "auth_recovery": {"active": {}}},
    ],
)
def test_invalid_status_keeps_import_receipt(client, payload):
    poll, get, _, _, marker = client
    marker.write_text("receipt", encoding="utf-8")
    get.return_value = payload
    assert poll() == {"action": "control_unavailable", "reason": "status_invalid"}
    assert marker.read_text(encoding="utf-8") == "receipt"


def test_status_timeout_is_repolled_without_reposting_heartbeat(client):
    poll, get, post, _, marker = client
    marker.write_text("receipt", encoding="utf-8")
    wrapped = OSError("private request details")
    wrapped.__cause__ = ReadTimeout("private request details")
    get.side_effect = [wrapped, {"ok": True, "auth_recovery": {"active": None}}]
    heartbeat = recovery.RecoveryHeartbeat()
    assert poll(heartbeat=heartbeat) == {
        "action": "control_unavailable",
        "reason": "status_request_failed",
        "error_type": "ReadTimeout",
    }
    assert marker.read_text(encoding="utf-8") == "receipt"
    assert poll(heartbeat=heartbeat) == {"action": "idle"}
    post.assert_called_once()
    assert get.call_count == 2
