"""Thread-owned REST pools and final assistant response decoding."""

import hmac
import json
import secrets
import threading

import requests

_HTTP_LOCAL = threading.local()
# Ephemeral cache identity, not a password verifier or a persistent fingerprint.
_POOL_KEY = secrets.token_bytes(32)


def _get_http_session(base_url, proxies, api_key, *, session_factory=None):
    """Keep one bounded, credential-isolated connection pool per worker thread."""
    factory = session_factory or requests.Session
    key = (
        base_url,
        tuple(sorted((proxies or {}).items())),
        hmac.digest(_POOL_KEY, api_key.encode("utf-8"), "sha256"),
        factory,
    )
    previous = getattr(_HTTP_LOCAL, "entry", None)
    if previous is not None and previous[0] == key:
        return previous[1]
    if previous is not None and hasattr(previous[1], "close"):
        previous[1].close()
    session = factory()
    if hasattr(session, "mount"):
        session.trust_env = False
        session.proxies = dict(proxies or {})
        adapter = requests.adapters.HTTPAdapter(
            pool_connections=2, pool_maxsize=2, max_retries=0
        )
        session.mount("http://", adapter)
        session.mount("https://", adapter)
    _HTTP_LOCAL.entry = (key, session)
    return session


def _message_text(response):
    """Only final assistant content is evidence; reasoning is not an answer."""
    raw = getattr(response, "content", None)
    payload = (
        json.loads(raw.decode("utf-8")) if isinstance(raw, bytes) else response.json()
    )
    choices = payload.get("choices") if isinstance(payload, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return None, None
    choice = choices[0]
    message = choice.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list):
        content = "".join(
            part["text"]
            for part in content
            if isinstance(part, dict)
            and part.get("type") in (None, "text")
            and isinstance(part.get("text"), str)
        )
    text = content.strip() if isinstance(content, str) else None
    return text or None, choice.get("finish_reason")
