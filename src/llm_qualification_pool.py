"""Bounded discovery, five-case qualification and failover for collection AI."""

import math
import re
import sqlite3
import threading
import time

import requests

from src.llm_analysis_policy import require_non_gpt_analysis_model
from src.llm_model_selector import LLMBackendUnavailableError
from src.llm_qualification_cases import CASES, INSTRUCTION, VERSION, exact_match
from src.llm_qualification_diagnostics import (
    report_fallback_selection,
    report_request_failure,
)
from src.llm_qualification_runtime import (
    QualificationCancelled,
    check_cancelled,
    shared_store,
    wait_for_slot,
)
from src.llm_qualification_store import catalog_miss_remaining, remaining_probes
from src.llm_qualification_transport import (
    ModelHttpError,
    ModelRateLimitedError,
    request_json,
)
from src.project_environment import getenv as project_getenv

MAX_CANDIDATES = 8
PROBE_TIMEOUT = 60
QUALIFICATION_TTL = 86400
MEDIA = re.compile(
    r"image|embedding|rerank|(?:^|[-_/])(?:tts|asr|ocr|video|audio)(?:$|[-_/])|flux",
    re.IGNORECASE,
)
_REFRESH_LOCK = threading.Lock()
_REFRESH_THREADS: dict[str, threading.Thread] = {}


def pool_enabled():
    return project_getenv("CROW_ANALYSIS_MODEL_POOL_ENABLED", "0").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def eligible_model(model):
    if not isinstance(model, str) or len(model) > 200 or MEDIA.search(model):
        return False
    try:
        require_non_gpt_analysis_model(model, setting="qualified analysis model")
    except ValueError:
        return False
    return bool(model.strip())


def qualified_score(row):
    return isinstance(row.get("score"), int) and row["score"] >= 4


def failure_cooldown(exc):
    # Failed calls count toward upstream abuse limits too, not just token quota.
    minimum = 3600 if getattr(exc, "status_code", None) in {401, 403} else 600
    return max(minimum, getattr(exc, "retry_after_seconds", 0))


class RequestBudgetExceeded(LLMBackendUnavailableError):
    def __init__(self):
        super().__init__("LLM backend unavailable: request scheduling budget exhausted")


class EmptyModelResponseError(LLMBackendUnavailableError):
    """Per-prompt empty output that should try fallbacks without disabling healthy models."""


class QualifiedModelPool:
    def __init__(
        self, config, *, proxies=None, store=None, session=None, cancel_event=None
    ):
        self.config = config
        self.probe_timeout = min(PROBE_TIMEOUT, max(1, float(config["timeout"])))
        self.store = store if store is not None else shared_store(config)
        self.cancel_event = (
            cancel_event if cancel_event is not None else threading.Event()
        )
        self._owns_session = session is None
        self.session = session or requests.Session()
        self.session.trust_env = False
        self.session.proxies = proxies or {}
        self.headers = {"Authorization": "Bearer " + config["api_key"]}

    def allowed_models(self):
        """Configuration authorizes exact IDs; discovery and stored scores do not."""
        models = [self.config.get("model"), *self.config.get("models", [])]
        return list(dict.fromkeys(name for name in models if eligible_model(name)))

    def available(self):
        return self._available(
            self.store.snapshot(), self.allowed_models(), time.time()
        )

    @staticmethod
    def _available(snapshot, allowed, now):
        if snapshot.get("cooldown_until", 0) > now:
            return []
        rows = snapshot["models"]
        return [
            name
            for name in allowed
            if name in rows
            and qualified_score(rows[name])
            and rows[name]["checked_at"] + QUALIFICATION_TTL > now
            and rows[name].get("blocked_until", 0) <= now
        ]

    @staticmethod
    def _cooldown_seconds(snapshot, allowed, now):
        # A missing candidate can still qualify. Never turn a scan lease or
        # next_scan into a business cooldown: a peer may publish a result sooner.
        rows = snapshot["models"]
        earliest = min(
            (rows.get(name, {}).get("blocked_until", 0) for name in allowed),
            default=0,
        )
        until = max(snapshot.get("cooldown_until", 0), earliest)
        return math.ceil(min(900, max(0, until - now)))

    def _scan_complete(self, snapshot):
        # Neither a new route nor an expired primary may hide behind a ready fallback.
        now = time.time()
        rows = snapshot["models"]
        return snapshot.get("scan_complete") and all(
            name in rows
            and (
                rows[name].get("blocked_until", 0) > now
                or rows[name]["checked_at"]
                + (QUALIFICATION_TTL if qualified_score(rows[name]) else 900)
                > now
            )
            for name in self.allowed_models()
        )

    def _backoff_qualification(self, exc):
        seconds = failure_cooldown(exc)
        if getattr(exc, "status_code", None) in {401, 403, 429} or not self.available():
            self.store.cool_down(seconds)
        else:
            self.store.defer_scan(seconds)

    def _reserve_send(self, model, slot_deadline):
        while True:
            check_cancelled(self.cancel_event)
            if time.monotonic() > slot_deadline:
                raise RequestBudgetExceeded()
            delay = self.store.reserve_request_slot()
            if delay is None:
                raise ModelRateLimitedError(0)
            if not delay:
                break
            if time.monotonic() + delay > slot_deadline:
                raise RequestBudgetExceeded()
            wait_for_slot(self.cancel_event, delay)
        check_cancelled(self.cancel_event)
        if time.monotonic() > slot_deadline:
            raise RequestBudgetExceeded()
        if self.store.snapshot().get("cooldown_until", 0) > time.time():
            raise ModelRateLimitedError(0)
        if model not in self.allowed_models():
            raise LLMBackendUnavailableError("LLM backend unavailable: excluded model")

    def request(self, model, content, *, probe=False, deadline=None):
        from src.llm_evidence_prompt import request_messages
        from src.llm_openai_compatible import _strip_json_markdown
        from src.llm_request_policy import MAX_OUTPUT_TOKENS

        check_cancelled(self.cancel_event)
        if model not in self.allowed_models():
            raise LLMBackendUnavailableError("LLM backend unavailable: excluded model")
        payload = {
            "model": model, "messages": request_messages(content), "temperature": 0,
            "max_tokens": 256 if probe else MAX_OUTPUT_TOKENS,
        }
        if self.config.get("reasoning_effort"):
            payload["reasoning_effort"] = self.config["reasoning_effort"]
        timeout = self.probe_timeout if probe else self.config["timeout"]
        slot_deadline = time.monotonic() + timeout
        if deadline is not None:
            slot_deadline = min(slot_deadline, deadline - timeout)
        self._reserve_send(model, slot_deadline)
        send_deadline = time.monotonic() + timeout
        if deadline is not None:
            send_deadline = min(deadline, send_deadline)

        def send(body, seconds):
            return request_json(
                self.session, "post", self.config["base_url"] + "/chat/completions",
                headers=self.headers, json=body, timeout=seconds,
                max_bytes=65536 if probe else 2097152,
            )

        try:
            try:
                body = send(payload, timeout)
            except ModelHttpError as http_exc:
                if http_exc.status_code != 400 or "reasoning_effort" not in payload:
                    raise
                self._reserve_send(model, send_deadline)
                remaining = send_deadline - time.monotonic()
                if remaining <= 0:
                    raise RequestBudgetExceeded() from None
                body = send({k: v for k, v in payload.items() if k != "reasoning_effort"}, remaining)
        except (RequestBudgetExceeded, QualificationCancelled):
            raise
        except (
            requests.RequestException,
            LLMBackendUnavailableError,
            ValueError,
        ) as exc:
            check_cancelled(self.cancel_event)
            report_request_failure(model, probe=probe, error=exc)
            if probe:
                self._backoff_qualification(exc)
            elif isinstance(exc, ModelHttpError) and exc.status_code in {401, 403, 429}:
                self.store.cool_down(failure_cooldown(exc))
            raise
        check_cancelled(self.cancel_event)
        try:
            value = body["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise LLMBackendUnavailableError(
                "LLM backend unavailable: invalid chat response"
            ) from None
        if not isinstance(value, str) or not _strip_json_markdown(value).strip():
            raise EmptyModelResponseError(
                "LLM backend unavailable: empty chat response"
            )
        return value

    def discover(self):
        check_cancelled(self.cancel_event)
        body = request_json(
            self.session,
            "get",
            self.config["base_url"] + "/models",
            headers=self.headers,
            timeout=min(10, self.probe_timeout),
            max_bytes=2097152,
        )
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, list) or len(data) > 10000:
            raise LLMBackendUnavailableError("LLM backend unavailable: invalid catalog")
        names = {
            row.get("id")
            for row in data
            if isinstance(row, dict) and eligible_model(row.get("id"))
        }
        candidates = [name for name in self.allowed_models() if name in names]
        if not candidates and any(
            not isinstance(row, dict)
            or not isinstance(row.get("id"), str)
            or not row["id"].strip()
            for row in data
        ):
            raise LLMBackendUnavailableError("LLM backend unavailable: invalid catalog")
        return candidates

    def ensure(self, *, continue_scan=True):
        check_cancelled(self.cancel_event)
        if not self.store.scan_lock.acquire(blocking=False):
            return self.available()
        try:
            return self._ensure(continue_scan=continue_scan)
        finally:
            self.store.scan_lock.release()

    def _ensure(self, *, continue_scan=True):
        from src.llm_evidence_prompt import EvidencePrompt

        allowed = self.allowed_models()
        if not allowed:
            return []
        snapshot = self.store.snapshot()
        now = time.time()
        if self._cooldown_seconds(snapshot, allowed, now):
            return []
        active = self._available(snapshot, allowed, now)
        if active and (not continue_scan or self._scan_complete(snapshot)):
            return active
        if not self.store.claim():
            return active
        cursor = snapshot["cursor"]
        complete = False
        catalog_miss = None
        resume_after = None
        deadline = time.monotonic() + 450
        try:
            candidates = self.discover()
            check_cancelled(self.cancel_event)
            if not candidates:
                if self.allowed_models() == allowed:
                    catalog_miss = allowed
                return []
            claimed = self.store.snapshot()
            records = claimed["models"]
            now = time.time()
            due = [
                name
                for name in candidates
                if name not in records
                or (
                    records[name].get("blocked_until", 0) <= now
                    and records[name]["checked_at"]
                    + (QUALIFICATION_TTL if qualified_score(records[name]) else 900)
                    <= now
                )
            ]
            ordered = remaining_probes(claimed, candidates, due)
            tested = 0
            for model in ordered[:MAX_CANDIDATES]:
                check_cancelled(self.cancel_event)
                if time.monotonic() + len(CASES) * (self.probe_timeout + 4) > deadline:
                    break
                start = time.monotonic()
                matches = []
                errors = []
                for source, expected in CASES:
                    try:
                        answer = self.request(
                            model,
                            EvidencePrompt(INSTRUCTION, source),
                            probe=True,
                            deadline=deadline,
                        )
                        matches.append(int(exact_match(answer, expected)))
                        errors.append(None)
                    except QualificationCancelled:
                        raise
                    except (ModelRateLimitedError, RequestBudgetExceeded):
                        # An account limit is not five wrong answers from this model.
                        return self.available()
                    except (
                        requests.RequestException,
                        LLMBackendUnavailableError,
                        ValueError,
                    ) as exc:
                        errors.append(
                            str(exc)
                            if isinstance(exc, LLMBackendUnavailableError)
                            else type(exc).__name__
                        )
                        self.store.record(
                            model,
                            {
                                "score": None,
                                "matches": matches,
                                "errors": errors,
                                "checked_at": time.time(),
                                "elapsed": round(time.monotonic() - start, 3),
                                "blocked_until": 0,
                                "version": VERSION,
                                "status": "probe_error",
                            },
                        )
                        if getattr(exc, "status_code", None) not in {401, 403, 429}:
                            resume_after = (candidates, model)
                        self._backoff_qualification(exc)
                        return self.available()
                score = sum(matches)
                self.store.record(
                    model,
                    {
                        "score": score,
                        "matches": matches,
                        "errors": errors,
                        "checked_at": time.time(),
                        "elapsed": round(time.monotonic() - start, 3),
                        "blocked_until": 0,
                        "version": VERSION,
                    },
                )
                tested += 1
            cursor = len(set(candidates) & self.store.snapshot()["models"].keys())
            complete = tested == len(due)
            return self.available()
        except QualificationCancelled:
            raise
        except (
            requests.RequestException,
            ValueError,
            LLMBackendUnavailableError,
        ) as exc:
            self._backoff_qualification(exc)
            return self.available()
        except RuntimeError:
            return active
        finally:
            self.store.finish(
                cursor, complete, catalog_miss=catalog_miss, resume_after=resume_after
            )

    def refresh_in_background(self):
        """Preflight never waits for a benchmark or claims a business item."""
        return self.refresh_with_cooldown()[0]

    def refresh_with_cooldown(self):
        active, reason, wait = self.refresh_status()
        return active, wait if reason == "model_pool_cooldown" else 0

    def refresh_status(self):
        """Report readiness and the next useful check from the same snapshot."""
        allowed = self.allowed_models()
        if not allowed:
            if self._owns_session:
                self.session.close()
            return [], None, 0
        snapshot = self.store.snapshot()
        now = time.time()
        active = self._available(snapshot, allowed, now)
        cooldown = self._cooldown_seconds(snapshot, allowed, now)
        if (
            cooldown
            or (active and self._scan_complete(snapshot))
            or snapshot["lease_until"] > now
            or snapshot["next_scan"] > now
        ):
            if self._owns_session:
                self.session.close()
            if cooldown:
                return active, "model_pool_cooldown", cooldown
            if not active:
                remaining = catalog_miss_remaining(snapshot, allowed, now)
                if remaining:
                    return [], "model_catalog_no_match", math.ceil(remaining)
            return active, None, 0
        key = self.store.key
        spawned = False
        with _REFRESH_LOCK:
            if key not in _REFRESH_THREADS:

                def run():
                    try:
                        self.ensure()
                    except (OSError, sqlite3.Error, RuntimeError, ValueError):
                        pass  # Remain unavailable; never consume an item's retry budget.
                    finally:
                        with _REFRESH_LOCK:
                            _REFRESH_THREADS.pop(key, None)
                        if self._owns_session:
                            self.session.close()

                thread = threading.Thread(
                    target=run, name="analysis-model-qualification", daemon=True
                )
                _REFRESH_THREADS[key] = thread
                thread.start()
                spawned = True
        if not spawned and self._owns_session:
            self.session.close()
        return active, None, 0

    def chat(self, content, *, model=None):
        check_cancelled(self.cancel_event)
        candidates = self.available()
        if model:
            candidates = [model] if model in candidates else []
        empty_failures = 0
        tried = 0
        # A healthy primary is never rotated away by historical shared route_cursor.
        for candidate in candidates:
            if candidate not in self.available():
                continue
            tried += 1
            try:
                answer = self.request(candidate, content)
                self.config["last_successful_model"] = candidate
                preferred = self.allowed_models()[0]
                if candidate != preferred:
                    report_fallback_selection(candidate, preferred=preferred)
                return answer
            except QualificationCancelled:
                raise
            except EmptyModelResponseError:
                check_cancelled(self.cancel_event)
                empty_failures += 1
            except (ModelRateLimitedError, RequestBudgetExceeded):
                break  # Do not spend the same account's quota on more aliases.
            except (requests.RequestException, LLMBackendUnavailableError, ValueError):
                check_cancelled(self.cancel_event)
                self.store.disable(candidate)
        if tried > 0 and empty_failures == tried:
            raise EmptyModelResponseError(
                "LLM backend unavailable: empty chat response across qualified models"
            )
        # Re-qualification is performed by the next worker preflight, not per item.
        raise LLMBackendUnavailableError(
            "LLM backend unavailable: qualified model pool exhausted or probing"
        )
