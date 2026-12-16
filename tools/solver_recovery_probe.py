"""Read-only NAS result projection, executed inside the existing PC2 container."""

import hashlib
import json
import re

# This file also runs standalone in the existing container. Never forward a
# free-form NAS reason: some include internal error text.
FAILURE_REASONS = {
    "collectors_unavailable",
    "requested_timeout",
    "pc1_claimed_timeout",
    "snapshot_ready_timeout",
    "pc2_claimed_timeout",
    "restarting_timeout",
    "verifying_timeout",
    "operator_pause_active",
    "desktop_manual_takeover",
    "stage_probe_failed",
    "stage_probe_unavailable",
    "challenge_changed",
    "pc2_recovery_failed",
    "other",
}


def _digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def project_recovery(response):
    """Keep terminal source evidence only. Never return an API payload or identifier."""
    if not isinstance(response, dict) or response.get("ok") is not True:
        raise ValueError("RecoveryStatusUnavailable")
    state = response.get("auth_recovery")
    if (
        not isinstance(state, dict)
        or state.get("enabled") is not True
        or "last_result" not in state
    ):
        raise ValueError("RecoveryStatusUnavailable")
    last = state["last_result"]
    if last is None:
        return None
    if not isinstance(last, dict) or last.get("status") not in ("failed", "succeeded"):
        raise ValueError("InvalidRecoveryResult")
    finished = last.get("finished_at_epoch")
    recovery = last.get("recovery_id")
    if (
        type(finished) not in (int, float)
        or not 0 < finished < 1e12
        or not isinstance(recovery, str)
        or not recovery.strip()
    ):
        raise ValueError("InvalidRecoveryIdentity")
    receipt = {
        "recovery_hash": _digest(recovery),
        "finished_at_epoch": finished,
        "outcome": "failed" if last["status"] == "failed" else "other_success",
    }
    request = last.get("manual_request_id")
    challenge = last.get("challenge_id")
    scope = last.get("scope")
    if (
        last["status"] == "succeeded"
        and last.get("trigger_reason") == "desktop_manual_completion"
        and isinstance(request, str)
        and re.fullmatch("[0-9a-f]{32}", request)
        and recovery == "auth-recovery-" + request
        and isinstance(challenge, str)
        and challenge.strip()
        and (scope, last.get("reason"))
        in (("seed", "seed_payload_verified"), ("detail", "captured_count_advanced"))
    ):
        receipt.update(
            outcome="manual_pass", scope=scope, challenge_hash=_digest(challenge)
        )
    return receipt


def project_recovery_sample(response):
    receipt = project_recovery(response)
    sample = {"receipt": receipt}
    if receipt and receipt["outcome"] == "failed":
        last = response["auth_recovery"]["last_result"]
        scope, reason = last.get("scope"), last.get("reason")
        # Keep the original receipt immutable for checkpoint replay and rollback.
        sample["failure"] = {
            "scope": scope if scope in ("seed", "detail") else "unknown",
            "reason": reason
            if isinstance(reason, str) and reason in FAILURE_REASONS
            else "other",
        }
    return sample


def validate_receipt(receipt):
    """Recheck the subprocess and persisted-file boundaries before using evidence."""
    if receipt is None:
        return None
    if not isinstance(receipt, dict):
        raise TypeError("InvalidReceipt")
    keys = {"recovery_hash", "finished_at_epoch", "outcome"}
    outcome = receipt.get("outcome")
    if outcome == "manual_pass":
        keys.update(("scope", "challenge_hash"))
        if receipt.get("scope") not in ("seed", "detail"):
            raise ValueError("InvalidReceiptScope")
    elif outcome not in ("other_success", "failed"):
        raise ValueError("InvalidReceiptOutcome")
    if receipt.keys() != keys:
        raise ValueError("InvalidReceiptFields")
    for key in ("recovery_hash", "challenge_hash"):
        if key in keys and (
            not isinstance(receipt[key], str)
            or not re.fullmatch("[0-9a-f]{64}", receipt[key])
        ):
            raise ValueError("InvalidReceiptHash")
    finished = receipt["finished_at_epoch"]
    if type(finished) not in (int, float) or not 0 < finished < 1e12:
        raise ValueError("InvalidReceiptTime")
    return receipt


def validate_recovery_sample(sample, *, persisted=False):
    if not isinstance(sample, dict) or "receipt" not in sample:
        raise ValueError("InvalidRecoverySample")
    allowed = {"receipt", "failure"}
    if persisted:
        allowed.add("at")
    if sample.keys() - allowed:
        raise ValueError("InvalidRecoverySampleFields")
    receipt = validate_receipt(sample["receipt"])
    if "failure" in sample:
        failure = sample["failure"]
        if (
            not receipt
            or receipt["outcome"] != "failed"
            or not isinstance(failure, dict)
            or failure.keys() != {"scope", "reason"}
            or failure["scope"] not in ("seed", "detail", "unknown")
            or not isinstance(failure["reason"], str)
            or failure["reason"] not in FAILURE_REASONS
        ):
            raise ValueError("InvalidRecoveryFailure")
    return sample


def main():
    # Imports and the credential stay in the container; never forward them to Docker.
    from src.collection_api_credentials import (
        RECOVERY_TOKEN_HEADER,
        configured_api_base,
    )
    from tools.internal_api_http import fetch_json
    from tools.pc2_auth_recovery import load_recovery_token
    from tools.pc2_solver_config import AUTH_RECOVERY_TOKEN_PATH

    url = configured_api_base() + "/collection/auth/recovery"
    headers = {RECOVERY_TOKEN_HEADER: load_recovery_token(AUTH_RECOVERY_TOKEN_PATH)}
    response = fetch_json(url, headers=headers, timeout=10)
    print(json.dumps(project_recovery_sample(response), allow_nan=False))


if __name__ == "__main__":
    main()
