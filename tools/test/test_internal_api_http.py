from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests

from tools import internal_api_http
from tools.safe_exception_diagnostics import safe_exception_text


@pytest.mark.parametrize("method", ["get", "post"])
@pytest.mark.parametrize(
    "error,diagnostic",
    [
        (requests.ReadTimeout("PRIVATE"), "TimeoutError: timeout"),
        (requests.ConnectTimeout("PRIVATE"), "TimeoutError: timeout"),
        (requests.ConnectionError("PRIVATE"), "ConnectionError: connection_error"),
        (
            requests.HTTPError("PRIVATE", response=SimpleNamespace(status_code=503)),
            "HTTPError: http_error status=503",
        ),
    ],
)
def test_transport_failure_preserves_safe_category(
    method, error, diagnostic, monkeypatch
):
    session = MagicMock()
    session.__enter__.return_value = session
    getattr(session, method).side_effect = error
    monkeypatch.setattr(internal_api_http, "_build_session", lambda: session)
    monkeypatch.setattr(internal_api_http, "request_headers", lambda *a, **kw: {})
    monkeypatch.setattr(internal_api_http, "request_verify", lambda *a: True)
    with pytest.raises(OSError) as raised:
        if method == "get":
            internal_api_http.fetch_json(
                "https://control.invalid/api/status", timeout=5
            )
        else:
            internal_api_http.post_json(
                "https://control.invalid/api/report_captcha", {}, timeout=5
            )
    assert raised.value is error
    assert safe_exception_text(raised.value) == diagnostic
    assert "PRIVATE" not in safe_exception_text(raised.value)


def test_fetch_json_ignores_proxy_env(monkeypatch) -> None:
    calls: list[dict[str, object]] = []

    class _Response:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        @staticmethod
        def json() -> dict[str, object]:
            return {"ok": True}

    class _Session:
        def __init__(self) -> None:
            self.trust_env = True
            self.proxies: dict[str, object] = {}

        def __enter__(self) -> "_Session":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def get(self, url: str, *, timeout: float, allow_redirects: bool):
            assert allow_redirects is False
            calls.append(
                {
                    "url": url,
                    "timeout": timeout,
                    "trust_env": self.trust_env,
                    "proxies": dict(self.proxies),
                }
            )
            return _Response()

    monkeypatch.setattr(internal_api_http.requests, "Session", _Session)

    payload = internal_api_http.fetch_json(
        "http://192.168.15.200:8001/api/status", timeout=5
    )

    assert payload == {"ok": True}
    assert calls == [
        {
            "url": "http://192.168.15.200:8001/api/status",
            "timeout": 5,
            "trust_env": False,
            "proxies": {"http": None, "https": None},
        }
    ]


def test_post_json_ignores_proxy_env(monkeypatch) -> None:
    calls: list[dict[str, object]] = []

    class _Response:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        @staticmethod
        def json() -> dict[str, object]:
            return {"status": "queued"}

    class _Session:
        def __init__(self) -> None:
            self.trust_env = True
            self.proxies: dict[str, object] = {}

        def __enter__(self) -> "_Session":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def post(
            self,
            url: str,
            *,
            json: dict[str, object],
            timeout: float,
            allow_redirects: bool,
        ):
            assert allow_redirects is False
            calls.append(
                {
                    "url": url,
                    "json": dict(json),
                    "timeout": timeout,
                    "trust_env": self.trust_env,
                    "proxies": dict(self.proxies),
                }
            )
            return _Response()

    monkeypatch.setattr(internal_api_http.requests, "Session", _Session)

    payload = internal_api_http.post_json(
        "http://192.168.15.200:8001/api/report_captcha",
        {"url": "https://sf.taobao.com/list/page"},
        timeout=10,
    )

    assert payload == {"status": "queued"}
    assert calls == [
        {
            "url": "http://192.168.15.200:8001/api/report_captcha",
            "json": {"url": "https://sf.taobao.com/list/page"},
            "timeout": 10,
            "trust_env": False,
            "proxies": {"http": None, "https": None},
        }
    ]
