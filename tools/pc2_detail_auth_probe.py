"""Verify a fresh detail request in PC2's imported browser session."""

from src.collection.adapters.taobao_auth_target import auth_target, same_auth_target
from tools.live_smoke_auth import _detail_page_has_ready_marker, is_challenge_page
from tools.pc2_solver_transport import log_event


def _unverified(reason: str) -> bool:
    # Never export a page address, response body or transport exception.
    log_event({"kind": "detail_auth_probe_unverified", "reason": reason})
    return False


def detail_payload_authenticated(html: str, final_url: str, target_url: str) -> bool:
    return (
        same_auth_target("detail", final_url, target_url)
        and not is_challenge_page(html, final_url)
        and _detail_page_has_ready_marker(html)
    )


def probe_detail_access(cdp_endpoint: str, target_url: str) -> bool:
    from playwright.sync_api import sync_playwright

    target_url = auth_target("detail", target_url)
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(cdp_endpoint, timeout=15000)
        page = None
        try:
            if not browser.contexts:
                return _unverified("context_missing")
            page = browser.contexts[0].new_page()
            response = page.goto(
                target_url, wait_until="domcontentloaded", timeout=45000
            )
            if response is None:
                return _unverified("response_missing")
            if response.status >= 400:
                return _unverified(
                    "http_server_error"
                    if response.status >= 500
                    else "http_client_error"
                )
            # Hydrated detail fields may appear after DOMContentLoaded.
            for attempt in range(21):
                html = page.content()
                final_url = page.url
                if is_challenge_page(html, final_url):
                    return _unverified("challenge_or_login")
                if detail_payload_authenticated(html, final_url, target_url):
                    return True
                if attempt < 20:
                    page.wait_for_timeout(500)
            return _unverified(
                "payload_missing"
                if same_auth_target("detail", final_url, target_url)
                else "target_changed"
            )
        finally:
            if page is not None:
                page.close()
            # Only the probe-owned page is closed; keep the external browser alive.
