from __future__ import annotations

import argparse
import importlib.util
import inspect
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from websocket import WebSocketException

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import browserless_seed_probe, taobao_login_health


def _load_auth_targets():
    # The desktop bundle carries this credential-free adapter without the full
    # collection engine. Load it by file path so package-level imports do not
    # pull unrelated collection modules into the authentication helper.
    target_path = (
        REPO_ROOT / "src" / "collection" / "adapters" / "taobao_auth_target.py"
    )
    spec = importlib.util.spec_from_file_location(
        "crow_taobao_auth_target", target_path
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"Missing Taobao authentication target module: {target_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_targets = _load_auth_targets()
canonical_auth_target = _targets.canonical_auth_target


LIST_URL_RE = re.compile(r"https://sf\.taobao\.com/list/", re.IGNORECASE)
DEFAULT_LIST_SAMPLES = (
    "https://sf.taobao.com/list/50025969__2.htm",
    "https://sf.taobao.com/list/200782003__1.htm",
)


class AuthPageUnavailable(RuntimeError):
    """No eligible page was observed; do not infer a login or challenge."""


class AuthPagePending(AuthPageUnavailable):
    """The selected page still showed a login or challenge."""


class CookieHealthPending(RuntimeError):
    def __init__(self, health: dict[str, object], *, scope: str = "") -> None:
        super().__init__(
            "The current detail page is open, but reusable list/detail Cookie health is not ready."
        )
        list_healthy = int(health.get("list_healthy_samples") or 0)
        detail_healthy = health.get("detail_http_healthy") is True
        blocking_scope = scope or (
            "seed"
            if not list_healthy and (detail_healthy or health.get("list_only_mode"))
            else "detail"
            if list_healthy and not detail_healthy
            else "both"
        )
        self.diagnostics = {
            "blocking_scope": blocking_scope,
            "list_healthy_samples": list_healthy,
            "detail_http_healthy": detail_healthy,
        }


def _canonical_detail_url(url: str) -> str:
    try:
        return canonical_auth_target("detail", str(url or ""))
    except (ValueError, TypeError):
        return ""


def _healthy_open_taobao_page(
    cdp_endpoint: str,
    *,
    required_target_id: str = "",
    require_detail: bool = False,
) -> dict[str, str]:
    # Inspect the already-open page through CDP. This deliberately does not
    # create, navigate, refresh, or close a browser target.
    selected_pending = False
    for target in taobao_login_health.list_cdp_targets(cdp_endpoint):
        if str(target.get("type") or "") != "page":
            continue
        if required_target_id and str(target.get("id") or "") != required_target_id:
            continue
        websocket_url = str(target.get("webSocketDebuggerUrl") or "").strip()
        if not websocket_url:
            continue
        try:
            evaluated = taobao_login_health.evaluate_cdp_expression(
                websocket_url,
                "JSON.stringify({html: document.documentElement.outerHTML, url: location.href})",
            )
            value = evaluated.get("result", {}).get("result", {}).get("value", "")
            snapshot = json.loads(value) if isinstance(value, str) else value
            html = str(snapshot.get("html") or "") if isinstance(snapshot, dict) else ""
            final_url = (
                str(snapshot.get("url") or target.get("url") or "")
                if isinstance(snapshot, dict)
                else str(target.get("url") or "")
            )
        except (OSError, RuntimeError, ValueError, WebSocketException) as exc:
            if required_target_id:
                raise AuthPageUnavailable(
                    "The selected page could not be inspected."
                ) from exc
            continue
        canonical_url = _canonical_detail_url(final_url)
        summary = browserless_seed_probe.summarize_list_page(html, final_url=final_url)
        if summary.get("body_has_challenge") or summary.get("body_has_login"):
            if required_target_id:
                selected_pending = True
            continue
        if canonical_url and len(str(html or "")) >= 1000:
            return {"kind": "detail", "html": html, "url": canonical_url}
        if (
            not require_detail
            and LIST_URL_RE.search(final_url)
            and summary.get("has_script") is True
        ):
            return {"kind": "list", "html": html, "url": str(final_url)}
    error = AuthPagePending if selected_pending else AuthPageUnavailable
    raise error("No healthy open Taobao detail page is available in the PC1 browser.")


def _healthy_open_detail_page(cdp_endpoint: str) -> tuple[str, str]:
    page = _healthy_open_taobao_page(cdp_endpoint, require_detail=True)
    if page.get("kind") != "detail":
        raise AuthPageUnavailable(
            "No healthy open Taobao detail page is available in the PC1 browser."
        )
    return str(page.get("html") or ""), str(page.get("url") or "")


def _validate_cookie_http(
    cookies: list[dict[str, Any]],
    detail_url: str,
    *,
    user_agent: str,
    allow_list_only: bool = False,
    scope: str = "",
    target_url: str = "",
) -> dict[str, Any]:
    session = browserless_seed_probe.build_session_from_playwright_cookies(cookies)
    list_healthy = 0
    samples = (
        ()
        if scope == "detail"
        else (target_url,)
        if scope == "seed"
        else DEFAULT_LIST_SAMPLES
    )
    for sample_url in samples:
        summary = browserless_seed_probe.probe_seed_page(
            sample_url,
            cookies=cookies,
            session=session,
            timeout=30,
            user_agent=user_agent,
        )
        classification = taobao_login_health.classify_taobao_health(
            "",
            final_url=str(summary.get("final_url") or sample_url),
            list_summary=summary,
            payload_present=summary.get("has_script") is True,
        )
        if scope == "seed" and (
            summary.get("status") != 200
            or not _targets.same_auth_target(
                "seed", sample_url, summary.get("final_url")
            )
        ):
            continue
        if classification.get("healthy") is True:
            list_healthy += 1

    detail_http_healthy = False
    if detail_url:
        detail_response = session.get(
            detail_url,
            headers=browserless_seed_probe.build_navigation_headers(
                target_url=detail_url,
                user_agent=user_agent,
                referer_url="https://sf.taobao.com/",
            ),
            timeout=45,
            allow_redirects=True,
        )
        detail_summary = browserless_seed_probe.summarize_list_page(
            detail_response.text,
            final_url=detail_response.url,
        )
        detail_http_healthy = (
            detail_response.status_code < 400
            and (
                scope != "detail"
                or _targets.same_auth_target("detail", detail_url, detail_response.url)
            )
            and not detail_summary.get("body_has_challenge")
            and not detail_summary.get("body_has_login")
        )
    list_only_mode = bool(allow_list_only and not detail_url)
    return {
        "list_healthy_samples": list_healthy,
        "detail_http_healthy": detail_http_healthy,
        "healthy": detail_http_healthy
        if scope == "detail"
        else list_healthy > 0 and (detail_http_healthy or list_only_mode),
        "list_only_mode": list_only_mode,
    }


def _verify_stage_page(page, scope, target_url):
    if not _targets.same_auth_target(scope, target_url, page.get("url")):
        raise AuthPageUnavailable("The selected page no longer matches the request.")
    if scope == "seed":
        html, url = page["html"], page["url"]
        if not _targets.seed_payload_is_authenticated(
            browserless_seed_probe.extract_list_payload(html),
            browserless_seed_probe.summarize_list_page(html, final_url=url),
            final_url=url,
            target_url=target_url,
        ):
            raise AuthPageUnavailable("No verified list payload is available.")


def complete_inplace_auth(
    *,
    cdp_endpoint: str,
    output_path: Path,
    allow_list_only: bool = False,
    required_target_id: str = "",
    scope: str = "",
    target_url: str = "",
) -> dict[str, Any]:
    if scope:
        if not required_target_id.strip() or scope not in {"seed", "detail"}:
            raise AuthPageUnavailable("Incomplete scoped authentication request.")
        try:
            target_url = _targets.auth_target(scope, target_url)
        except ValueError as exc:
            raise AuthPageUnavailable("Invalid stage target.") from exc
    if required_target_id or allow_list_only:
        page = (
            _healthy_open_taobao_page(
                cdp_endpoint,
                required_target_id=required_target_id,
                require_detail=not allow_list_only,
            )
            if required_target_id
            else _healthy_open_taobao_page(cdp_endpoint)
        )
        page_kind = str(page.get("kind") or "")
        detail_url = str(page.get("url") or "") if page_kind == "detail" else ""
        if scope:
            _verify_stage_page(page, scope, target_url)
    else:
        _html, detail_url = _healthy_open_detail_page(cdp_endpoint)
        page_kind = "detail"
    if scope and page_kind != {"seed": "list", "detail": "detail"}.get(scope):
        raise RuntimeError("The selected page does not match the authentication stage.")
    cookies = browserless_seed_probe.export_cdp_cookies(
        cdp_endpoint,
        origins=(
            "https://sf.taobao.com",
            "https://sf-item.taobao.com",
            "https://susong-item.taobao.com",
            "https://login.taobao.com",
        ),
    )
    if not cookies:
        raise RuntimeError("The PC1 browser did not expose any Taobao cookies.")
    user_agent = browserless_seed_probe.resolve_cdp_user_agent(cdp_endpoint)
    validator = _validate_cookie_http
    if len(inspect.signature(validator).parameters) <= 2:
        health = validator(cookies, detail_url)
    else:
        health = validator(
            cookies,
            detail_url,
            user_agent=user_agent,
            allow_list_only=allow_list_only,
            **({"scope": scope, "target_url": target_url} if scope else {}),
        )
    if health.get("healthy") is not True:
        raise CookieHealthPending(health, scope=scope)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    candidate_fd, candidate_name = tempfile.mkstemp(
        prefix="taobao-cookies.inplace-candidate.",
        suffix=".json",
        dir=str(output_path.parent),
    )
    os.close(candidate_fd)
    candidate_path = Path(candidate_name)
    try:
        browserless_seed_probe.write_cookie_snapshot(cookies, candidate_path)
        os.replace(candidate_path, output_path)
    finally:
        candidate_path.unlink(missing_ok=True)

    result = {
        "ok": True,
        "browser_process_preserved": True,
        "open_detail_dom_healthy": page_kind == "detail",
        "detail_http_healthy": health["detail_http_healthy"],
        "list_healthy_samples": health["list_healthy_samples"],
        "official_snapshot_promoted": True,
    }
    if health.get("list_only_mode") is True:
        result["open_list_dom_healthy"] = True
        result["list_only_mode"] = True
    if scope:
        result["validated_scope"] = scope
    return result


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Complete PC1 Taobao auth without restarting or navigating Chrome."
    )
    parser.add_argument("--cdp-endpoint", required=True)
    parser.add_argument("--output-path", type=Path, required=True)
    parser.add_argument("--allow-list-only", action="store_true")
    parser.add_argument("--required-target-id", default="")
    parser.add_argument("--stage-stdin", action="store_true")
    return parser


def _read_stage(stream) -> dict[str, str]:
    raw = stream.readline(8193)
    if len(raw) > 8192:
        raise ValueError("Oversized authentication stage.")
    value = json.loads(raw)
    if (
        not isinstance(value, dict)
        or set(value) != {"scope", "target_url"}
        or value["scope"] not in ("seed", "detail")
        or not isinstance(value["target_url"], str)
    ):
        raise ValueError("Invalid authentication stage.")
    return value


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        stage = _read_stage(sys.stdin.buffer) if args.stage_stdin else {}
        if stage and args.allow_list_only:
            raise ValueError("Use only the scope supplied by the recovery.")
        result = complete_inplace_auth(
            cdp_endpoint=args.cdp_endpoint,
            output_path=args.output_path,
            allow_list_only=args.allow_list_only or stage.get("scope") == "seed",
            required_target_id=args.required_target_id,
            **stage,
        )
    except Exception as exc:  # noqa: BLE001 -- CLI must return only the redacted failure envelope
        print(
            json.dumps(
                {
                    "ok": False,
                    "official_snapshot_promoted": False,
                    "error_type": type(exc).__name__,
                    **(exc.diagnostics if isinstance(exc, CookieHealthPending) else {}),
                },
                ensure_ascii=False,
            )
        )
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
