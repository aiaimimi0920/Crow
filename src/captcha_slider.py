from __future__ import annotations

import logging
import random
import uuid
import websocket

from .captcha_cdp_command import cdp_connection_is_closed
from .captcha_challenge_binding import challenge_input_binding, input_target_matches, root_frame
from .captcha_dom import eval_in_all_frames
from .captcha_slider_geometry import geometry_expression
from .captcha_verification import ready_target_matches, retry_failure_is_terminal

logger = logging.getLogger(__name__)


class CaptchaSliderMixin:
    def _remaining_drag_distance(self, slider_info, track_rect, track_width):
        remaining = None
        if isinstance(track_rect, dict):
            track_right = float(track_rect.get("left") or 0) + float(
                track_rect.get("width") or 0
            )
            slider_right = float(slider_info.get("x") or 0) + float(
                slider_info.get("width") or 0
            )
            candidate = track_right - slider_right
            # Border/rounding can leave the handle up to 2px past the endpoint.
            # This is known terminal geometry, not missing geometry: never
            # replace it with another full-track drag.
            if -2 <= candidate <= track_width + slider_info["width"]:
                remaining = max(0, candidate)
            track_offset_width = float(track_rect.get("offsetWidth") or 0)
            handle_offset_width = float(track_rect.get("handleOffsetWidth") or 0)
            current_handle_left = track_rect.get("handleOffsetLeft")
            if (
                track_offset_width > 0
                and handle_offset_width > 0
                and current_handle_left is not None
            ):
                # offset* values are layout pixels; mouse input uses viewport
                # CSS pixels, including the track's element/ancestor scaling.
                css_scale = float(track_rect.get("width") or 0) / track_offset_width
                offset_remaining = (
                    track_offset_width
                    - handle_offset_width
                    - float(current_handle_left)
                ) * css_scale
                if (
                    css_scale > 0
                    and -2 <= offset_remaining <= track_width + slider_info["width"]
                ):
                    remaining = max(0, offset_remaining)
        if remaining == 0:
            return 0
        if remaining is None:
            remaining = track_width - slider_info["width"] + 2
        # F7 (round 2): the old hard 1000px cap silently truncated drags on
        # wide tracks -- live NC stretched to a 1234px track inside a 1280px
        # headless viewport needs ~1204px, so the handle stopped at ~83%
        # and NC never registered a pass. `remaining` is already bounded by
        # the candidate / offset sanity checks above; cap only at the track's
        # full span as a safety net.
        return max(1, min(remaining, track_width + slider_info["width"]))

    def _find_slider_once(self):
        """Run one slider lookup pass and return slider info dict or None."""
        value = self._read_slider_geometry(
            binding_key="__crow_slider_" + uuid.uuid4().hex
        )
        if isinstance(value, dict) and value.get("found"):
            return value
        return None

    def _read_slider_geometry(self, *, binding_key=None):
        before = root_frame(self) if getattr(self, "_navigation_trace", None) else None
        expression = geometry_expression(
            self.SLIDER_SELECTORS, self.TRACK_SELECTORS, binding_key=binding_key
        )
        ret = self._send_cdp(
            "Runtime.evaluate",
            {"expression": eval_in_all_frames(expression), "returnByValue": True},
        )
        value = (ret or {}).get("result", {}).get("value")
        if (
            binding_key and isinstance(value, dict) and value.get("found") and value.get("href")
            and getattr(self, "target_url", None)
            and self._solver_target_scope(self.target_url) in {"seed", "detail"}
            and not ready_target_matches(value, self.target_url)
        ):
            if before is None:
                logger.info("[SOLVER] Slider input binding: result=frame_unavailable")
                return None
            binding = challenge_input_binding(self, value, before=before)
            if binding is None:
                logger.info("[SOLVER] Slider input binding: result=%s", self._last_challenge_binding_result)
                return None
            value["_challenge_binding"] = binding
            logger.info("[SOLVER] Slider input binding: result=accepted")
        elif binding_key and not (isinstance(value, dict) and value.get("found")):
            logger.info("[SOLVER] Slider input binding: result=geometry_missing")
        return value

    def _repair_zero_width_track(self, slider_info):
        """Widen a degenerate (0-width) NC ``.track`` before dragging.

        nch5 ships ``._nc .stage1 .track {width:0}`` and only materialises
        the track span inside its drag handler, with travel clamped to
        ``X <= a <= X + track.width - k``.  A 0-width track collapses the
        clamp (travel <= 0): the handle never moves even though the
        solver-side geometry looks healthy (the snapshot measures the
        slider span, not ``.track``).  Repair once per attempt from the
        live geometry: ``track.width = .slider width - handle width``.
        Idempotent - tracks already wide enough are left untouched and
        pages without ``.track`` are no-ops.
        """
        if not self.ws:
            return
        # F8-gate: nch5 only collapses .track to 0px.  When the snapshot
        # already reports a materialised track (>50px) the repair JS is a
        # guaranteed no-op, so skip the CDP round-trip (this also keeps
        # scripted unit-test harnesses - which hand in the 340px default
        # for track_rect=None - from consuming a scripted reply).
        try:
            tw = float((slider_info or {}).get("track_width") or 0)
        except (TypeError, ValueError):
            tw = 0.0
        if tw > 50:
            return
        repair_js = """(function(){
            function q(s){try{return document.querySelector(s)}catch(e){return null}}
            var track=q('.track'), slider=q('.slider');
            if(!track||!slider) return null;
            var sr=slider.getBoundingClientRect();
            if(!(sr.width>0)) return null;
            var btn=q('.button')||q('#nc_1_n1t');
            var br=btn?btn.getBoundingClientRect():null;
            var bw=(br&&br.width>0)?br.width:((btn&&btn.offsetWidth)||52);
            var w=Math.round(sr.width-bw);
            if(w<=0) return null;
            if(track.getBoundingClientRect().width>=w) return 0;
            track.style.width=w+'px';
            return w;
        })()"""
        try:
            raw = self._send_cdp(
                "Runtime.evaluate", {"expression": repair_js, "returnByValue": True}
            )
            applied = (raw or {}).get("result", {}).get("value")
            if applied:
                logger.info(
                    "[SOLVER] NC .track was 0-width (slider %.0fpx); widened to %spx before drag.",
                    float((slider_info or {}).get("width") or 0), applied,
                )
        except BaseException:
            pass

    def _find_slider(self, max_retries=15, retry_delay=1):
        """Find slider element using multiple selectors. Returns slider info dict or None."""

        attempts = max(int(max_retries or 0), 1)
        for attempt in range(attempts):
            if self._stop_if_cancelled():
                return None
            slider_info = self._find_slider_once()
            if slider_info:
                return slider_info

            logger.info("[SOLVER] Slider not found; retrying attempt=%s/%s", attempt + 1, attempts)
            if attempt + 1 < attempts and retry_delay:
                self._wait_interruptibly(retry_delay)

        return None

    def _confirm_missing_slider(self, summary):
        """Confirm a newly visible, bound slider once, without restarting navigation."""
        if summary.get("readyState") == "loading" and not summary.get("hasSlider"):
            summary = self._wait_for_loading_document(summary)
        if summary.get("readyState") == "interactive" and not any(
            summary.get(key)
            for key in ("probeFailed", "hasSlider", "authenticatedPage", "loginRequired")
        ):
            # The challenge can start mounting after preflight. Reuse its
            # existing bounded wait before treating this document as terminal.
            self._poll_until_authenticated()
            summary = self._refresh_challenge_summary(summary)
        slider = None
        if (
            not summary.get("probeFailed")
            and summary.get("hasSlider")
            and input_target_matches(self, summary)
        ):
            slider = self._find_slider(max_retries=1, retry_delay=0)
        return slider, summary

    def _get_track_width(self):
        """Dynamically get the slider track width using multiple selectors."""
        rect = self._get_track_rect()
        if rect:
            logger.info("[SOLVER] Track width: %spx", rect["width"])
            return rect["width"]

        # Fallback: try to get from viewport if track not found
        logger.warning("[SOLVER] Could not detect track width; using fallback 340px")
        return 340

    def _get_track_rect(self):
        """Return the live track rectangle so drag distance follows the current handle position."""
        geometry = self._read_slider_geometry()
        value = geometry.get("track_rect") if isinstance(geometry, dict) else None
        if isinstance(value, dict) and float(value.get("width") or 0) > 50:
            return value
        return None

    def _slider_track_geometry(self, slider_info):
        if "track_rect" in slider_info:
            rect = slider_info["track_rect"]
            return (rect["width"] if rect else 340), rect
        # Legacy injected/local callers have not supplied an atomic DOM snapshot.
        return self._get_track_width(), self._get_track_rect()

    def _verify_success(self):
        """Check if captcha was solved."""
        local_mock_mode = self._local_mock_verification_mode()
        self._last_mock_terminal_state = None
        js_check = """
        (function() {
            var successKeywords = ['验证通过', '通过验证', '验证成功', '验证已通过'];
            var errorKeywords = ['失败', '错误', '再试', 'error', 'fail'];

            function scanDoc(doc) {
                var text = (doc.body && doc.body.innerText) ? doc.body.innerText : '';
                var hasSuccess = false;
                var hasError = false;

                for (var i = 0; i < successKeywords.length; i++) {
                    if (text.trim() === successKeywords[i]) {
                        hasSuccess = true;
                        break;
                    }
                }

                for (var j = 0; j < errorKeywords.length; j++) {
                    if (text.indexOf(errorKeywords[j]) !== -1) {
                        hasError = true;
                        break;
                    }
                }

                // Check for NC success class
                if (hasCompletedNCWidget(doc)) hasSuccess = true;

                // Check if slider is still visible
                var sliderVisible = hasActiveVerificationMatch(doc, __VERIFY_SLIDER_SELECTOR__);
                var challengeVisible = hasActiveVerificationMatch(doc, __VERIFY_CHALLENGE_SELECTOR__);
                var errorText = hasError;
                var errorWidget = hasVisibleMatch(doc, __NC_ERROR_SELECTOR__);
                hasError = hasError || errorWidget;

                return {
                    hasSuccess: hasSuccess,
                    hasError: hasError,
                    errorText: errorText,
                    errorWidget: errorWidget,
                    sliderVisible: sliderVisible,
                    challengeVisible: challengeVisible,
                    ncPresent: !!(function(){ try { return !!(doc.defaultView && doc.defaultView.nc && doc.defaultView.nc.fsm); } catch(e){ return false; } })()
                };
            }

            var result = null;
            visitAccessibleDocuments(function(doc) {
                var scanned = scanDoc(doc);
                if (result === null) { result = scanned; return null; }
                // Only main-document success is evidence; visible frames can veto it.
                result.hasError = result.hasError || scanned.hasError;
                result.errorText = result.errorText || scanned.errorText;
                result.errorWidget = result.errorWidget || scanned.errorWidget;
                result.sliderVisible = result.sliderVisible || scanned.sliderVisible;
                result.challengeVisible = result.challengeVisible || scanned.challengeVisible;
                result.ncPresent = result.ncPresent || scanned.ncPresent;
                return null;
            }, true);
            var mockState = window.__mockSliderState || null;
            var mockStatusNode = document.getElementById('mock-slider-status');
            var mockTrack = document.getElementById('mock-slider-track');
            var mockHandle = document.getElementById('mock-slider-handle');
            var mockStatusText = mockStatusNode && mockStatusNode.innerText ? String(mockStatusNode.innerText) : '';
            var mockChallengeVisible = !!(
                (mockTrack && mockTrack.offsetParent !== null) ||
                (mockHandle && mockHandle.offsetParent !== null)
            );
            return {
                success: result.hasSuccess && !result.sliderVisible && !result.challengeVisible,
                successDetected: result.hasSuccess,
                sliderGone: !result.sliderVisible,
                challengeGone: !result.challengeVisible,
                hasError: result.hasError,
                errorText: result.errorText,
                errorWidget: result.errorWidget,
                noError: !result.hasError,
                href: document.location ? String(document.location.href) : '',
                readyState: document.readyState || '',
                mockStateSuccess: !!(mockState && mockState.success),
                mockStateFailure: !!(mockState && mockState.failure),
                mockResolution: mockState && mockState.resolution ? String(mockState.resolution) : '',
                mockStatusText: mockStatusText,
                mockVerifyMode: mockState && mockState.config && mockState.config.verifyMode ? String(mockState.config.verifyMode) : '',
                mockChallengeVisible: mockChallengeVisible,
                ncPresent: !!result.ncPresent
            };
        })()
        """

        ret = self._send_cdp("Runtime.evaluate", {
            "expression": eval_in_all_frames(js_check),
            "returnByValue": True
        })

        if ret and "result" in ret and ret["result"].get("value"):
            result = ret["result"]["value"]
            log_parts = [
                "[SOLVER] Verification: "
                f"success={result.get('success')}",
                f"sliderGone={result.get('sliderGone')}",
                f"challengeGone={result.get('challengeGone')}",
                f"hasError={result.get('hasError')}",
            ]
            if (
                type(result.get("errorText")) is bool
                and type(result.get("errorWidget")) is bool
            ):
                log_parts.extend(
                    [
                        f"errorText={result['errorText']}",
                        f"errorWidget={result['errorWidget']}",
                    ]
                )
            if local_mock_mode:
                log_parts.extend([
                    f"mockSuccess={result.get('mockStateSuccess')}",
                    f"mockFailure={result.get('mockStateFailure')}",
                    f"mockMode={result.get('mockVerifyMode') or local_mock_mode}",
                ])
            logger.info("[SOLVER] %s", ", ".join(log_parts))
            no_error = bool(result.get("noError", not result.get("hasError")))
            if local_mock_mode:
                mock_state_success = bool(result.get("mockStateSuccess"))
                mock_state_failure = bool(result.get("mockStateFailure"))
                mock_challenge_visible = bool(result.get("mockChallengeVisible"))
                mock_status_text = str(result.get("mockStatusText") or "")
                mock_status_lower = mock_status_text.lower()
                mock_has_success_text = any(
                    keyword in mock_status_text for keyword in ("验证通过", "通过验证", "验证成功", "验证已通过")
                ) or ("success" in mock_status_lower)
                mock_has_error_text = any(
                    keyword in mock_status_text for keyword in ("失败", "错误", "再试")
                ) or ("error" in mock_status_lower) or ("fail" in mock_status_lower)
                if mock_state_failure or mock_has_error_text or not no_error:
                    if local_mock_mode == "explicit_fail":
                        self._last_mock_terminal_state = "manual_required"
                    elif mock_state_failure:
                        self._last_mock_terminal_state = "terminal_failure"
                    return False
                if local_mock_mode == "teardown_only":
                    return bool(mock_state_success and not mock_challenge_visible)
                return bool(mock_state_success and mock_has_success_text)
            # 双信号判定：
            # 1) 经典信号——成功关键词可见且落在绑定目标页；
            # 2) gone-signal——NC 可能整体拆掉组件并直接跳转（punish 页回跳
            #    详情、本地 mock 页跳走），此时没有成功关键词、href 也不再是
            #    目标页。挑战在拖拽前必然存在，拖后「组件干净消失 + 页面确实
            #    导航离开 + 无错误痕迹」即 NC 自己的通过判定。
            target_matches = ready_target_matches(
                result, getattr(self, "target_url", None)
            )
            pre_drag_href = str(getattr(self, "_last_pre_drag_href", "") or "")
            post_drag_href = str(result.get("href") or "")
            navigated_after_drag = bool(
                pre_drag_href and post_drag_href and pre_drag_href != post_drag_href
            )
            # F5b (round 2): the strict gone-signal demanded the NC widget to
            # vanish on the post-drag document, but the live chain re-renders a
            # fresh nch5 slider on the punish page (#nc_1_n1z + .nc-container),
            # so sliderGone/challengeGone stayed False there forever, while the
            # login page only arrived after the 6-check window closed.
            # Navigation onto a document that no longer matches the challenge
            # target proves the old challenge document was replaced and its
            # widget destroyed with it; keep the strict widget-gone path for
            # documents that still match the target.
            challenge_doc_gone = (
                result.get("sliderGone") is True
                and result.get("challengeGone") is True
            )
            off_challenge_document = not target_matches
            nc_gone_success = bool(
                navigated_after_drag
                and result.get("noError") is True
                and result.get("hasError") is False
                and result.get("readyState") in ("interactive", "complete")
                and (challenge_doc_gone or off_challenge_document)
            )
            # F9: nch5's FSM can reach "pass" while the widget stays on
            # screen and the page never navigates (callback-only pages,
            # e.g. the local test fixture whose callback only repaints).
            # Poll the main frame directly - eval_in_all_frames merges are
            # frame-scoped and window.nc lives in the top document only.
            # The widget resets right after the pass state, so latch the
            # first sighting for this drag attempt.
            nc_pass = False
            if result.get("ncPresent"):
                # F9: only poll the widget FSM when an NC instance was
                # actually seen - keeps the CDP call count unchanged on
                # pages (and unit-test mocks) without window.nc.
                try:
                    raw = self._send_cdp(
                        "Runtime.evaluate",
                        {
                            "expression": (
                                "(function(){try{var w=window.nc;"
                                "if(w&&w.fsm&&w.fsm.current==='pass')return true;"
                                "}catch(e){}"
                                "try{return !!document.querySelector('.stage2,.nc-success');"
                                "}catch(e){}return false;})()"
                            ),
                            "returnByValue": True,
                        },
                    )
                    nc_value = (raw or {}).get("result", {}).get("value")
                    # Strict identity: unit-test mocks answer every
                    # _send_cdp with the js_check dict, truthy but not a
                    # pass.
                    nc_pass = nc_value is True
                except BaseException:
                    pass
            if nc_pass:
                self._nc_pass_seen = True
            return bool(
                (
                    result.get("noError") is True and result.get("hasError") is False
                    and result.get("sliderGone") is True and result.get("challengeGone") is True
                    and result.get("success") is True
                    and result.get("ncPassed") is not False
                    and target_matches
                )
                or nc_gone_success
                or getattr(self, "_nc_pass_seen", False)
            )

        return False

    def _verify_slider_endpoint(self):
        """No remaining travel permits verification only, never another gesture."""
        logger.info(
            "[SOLVER] Slider endpoint reached; verifying without further input."
        )
        if self._wait_for_verification_success():
            self.last_failure_reason = None
            self._close_solver_ws()
            return True
        if self.last_failure_reason != "manual_required":
            self._preflight_retryable_failure("slider_endpoint_unconfirmed")
        return False

    def _wait_for_verification_success(self, max_checks=6):
        """Poll verification briefly because challenge UI teardown can lag behind the drag."""
        def transport_closed():
            if not cdp_connection_is_closed(self):
                return False
            if not self._stop_if_cancelled():
                self.last_failure_reason = "cdp_unavailable"
            return True

        checks = max(int(max_checks or 0), 1)
        local_mock_target = self._is_local_mock_slider_target()
        local_mock_mode = self._local_mock_verification_mode()
        self._last_mock_terminal_state = None
        if local_mock_target:
            checks = max(checks, 10)
        retry_failure_samples = 0
        for check_index in range(checks):
            if self._stop_if_cancelled() or transport_closed():
                return False
            if self._verify_success():
                return True
            if transport_closed():
                return False
            if not local_mock_target:
                if check_index == 0:
                    # Read existing explicit success early, but keep failure and
                    # payload sampling behind the original settling interval.
                    self._wait_interruptibly(random.uniform(1.8, 2.4))
                    if self._stop_if_cancelled() or transport_closed():
                        return False
                challenge_summary = self._page_challenge_summary()
                if transport_closed():
                    return False
                if challenge_summary.get("authenticatedPage"):
                    logger.info("[SOLVER] Auction page became accessible after drag; treating as solved.")
                    return True
                if retry_failure_is_terminal(
                    challenge_summary, getattr(self, "target_url", None)
                ):
                    retry_failure_samples += 1
                else:
                    retry_failure_samples = 0
                if retry_failure_samples >= 2:
                    return False
            terminal_state = self._last_mock_terminal_state
            if terminal_state == "manual_required":
                self.last_failure_reason = "manual_required"
                return False
            if terminal_state == "terminal_failure":
                return False
            if local_mock_target and local_mock_mode == "explicit_fail":
                challenge_summary = self._page_challenge_summary()
                if challenge_summary.get("explicitFailure"):
                    self.last_failure_reason = "manual_required"
                    return False
            if check_index < checks - 1:
                if local_mock_target:
                    self._wait_interruptibly(0.15)
                else:
                    self._wait_interruptibly(random.uniform(0.6, 1.1))
        return False

    def _generate_bezier_path(self, start_x, start_y, target_x, target_y):
        """Generate a realistic human-like mouse path using a Cubic Bezier curve."""
        distance = ((target_x - start_x)**2 + (target_y - start_y)**2)**0.5
        p0 = (start_x, start_y)
        p3 = (target_x, target_y)

        # More subtle bow - humans don't always bow much
        bow = random.choice([1, -1]) * random.uniform(0.8, 4.5)

        # More varied control points
        p1_x = start_x + (target_x - start_x) * random.uniform(0.15, 0.45)
        p1_y = start_y + bow + random.uniform(-1.5, 1.5)

        p2_x = start_x + (target_x - start_x) * random.uniform(0.55, 0.85)
        p2_y = target_y + bow/3 + random.uniform(-1.5, 1.5)

        # More varied point density
        num_points = int(distance / random.uniform(2, 6))
        num_points = max(15, min(num_points, 80))

        path = []
        for i in range(num_points + 1):
            t = i / num_points

            # Bezier formula
            x = (1-t)**3 * p0[0] + 3 * (1-t)**2 * t * p1_x + 3 * (1-t) * t**2 * p2_x + t**3 * p3[0]
            y = (1-t)**3 * p0[1] + 3 * (1-t)**2 * t * p1_y + 3 * (1-t) * t**2 * p2_y + t**3 * p3[1]

            # More realistic jitter - humans shake more
            x += random.uniform(-2, 2)
            y += random.uniform(-2.5, 2.5)

            # Custom easing - slow start, fast middle, very slow end
            ease_t = t * t * (3 - 2 * t)

            path.append((x, y, ease_t))

        return path

    def _dispatch_mouse(self, event_type, x, y, *, buttons=0, click_count=0):
        """Send a CDP mouse event. Drag moves MUST keep buttons=1 or NC ignores the path."""
        params = {
            "type": event_type,
            "x": x,
            "y": y,
            "pointerType": "mouse",
            "modifiers": 0,
            "buttons": int(buttons),
        }
        if event_type in {"mousePressed", "mouseReleased"}:
            params["button"] = "left"
            params["clickCount"] = click_count or 1
        elif event_type == "mouseMoved" and buttons:
            params["button"] = "left"
        if event_type == "mousePressed":
            # The input may reach Chromium even if its acknowledgement is lost.
            self._cdp_mouse_down = True
            self._cdp_mouse_position = (x, y)
        result = self._send_cdp("Input.dispatchMouseEvent", params)
        if result is not None:
            self._cdp_mouse_position = (x, y)
            if event_type in {"mousePressed", "mouseReleased"}:
                self._cdp_mouse_down = event_type == "mousePressed"
            return True
        logger.warning("[SOLVER] CDP mouse input is unavailable; returning to bounded retry.")
        self._release_cdp_mouse()
        if not self._stop_if_cancelled():
            self.last_failure_reason = "cdp_unavailable"
        return False

    def _remember_pre_drag_href(self):
        """Snapshot location.href right before a drag gesture.

        NC can signal success by tearing down the whole widget and navigating
        the page instead of revealing a success keyword. The orchestrator calls
        this before every drag so _verify_success can compare the post-drag
        href and treat a clean navigation as NC's own pass verdict. Best
        effort: any CDP failure simply disables the gone-signal for this drag.
        """
        # F9: the pass latch is per-attempt; a fresh drag clears any
        # sighting recorded during the previous attempt.
        self._nc_pass_seen = False
        try:
            response = self._send_cdp(
                "Runtime.evaluate",
                {"expression": "location.href", "returnByValue": True},
            )
            value = response.get("result", {}).get("value") if response else None
            self._last_pre_drag_href = str(value) if value else ""
        except BaseException:  # noqa: BLE001 - snapshot must never break the drag
            self._last_pre_drag_href = ""

    def _do_drag(self, start_x, start_y, distance):
        """CDP drag with one bounded retry on websocket dispatch timeout."""
        for cdp_attempt in range(2):
            try:
                return self._dispatch_drag_path(start_x, start_y, distance)
            except websocket.WebSocketTimeoutException:
                if cdp_attempt == 0:
                    logger.info(
                        "[SOLVER] CDP drag dispatch timed out; retrying once"
                    )
                    self._wait_interruptibly(0.25)
                    continue
                raise
        return None

    def _dispatch_drag_path(self, start_x, start_y, distance):
        """Dispatch a bounded forward drag with short waits and button release."""
        target_x = start_x + distance
        target_y = start_y + random.uniform(-1.0, 1.0)

        # 1. Move near the handle (no button), then onto it.
        pre_x = start_x - random.uniform(14, 30)
        pre_y = start_y + random.uniform(-6, 6)
        if not self._dispatch_mouse("mouseMoved", pre_x, pre_y, buttons=0):
            return None
        self._wait_interruptibly(random.uniform(0.08, 0.18))

        if not self._dispatch_mouse(
            "mouseMoved",
            start_x + random.uniform(-0.6, 0.6),
            start_y + random.uniform(-0.6, 0.6),
            buttons=0,
        ):
            return None
        self._wait_interruptibly(random.uniform(0.03, 0.07))

        # 2. Press with a short hesitation.
        if not self._dispatch_mouse(
            "mousePressed", start_x, start_y, buttons=1, click_count=1
        ):
            return None
        self._wait_interruptibly(random.uniform(0.04, 0.10))

        # 3. Execute the path using the configured short-duration range.
        path = self._generate_bezier_path(start_x, start_y, target_x, target_y)
        n = max(len(path), 1)
        target_duration = random.uniform(0.30, 0.60)
        per_point = target_duration / n
        last_x = start_x
        for px, py, _t in path:
            delay = per_point * random.uniform(0.65, 1.35)
            if random.random() < 0.06:
                delay += random.uniform(0.008, 0.025)
            self._wait_interruptibly(delay)
            # Keep input inside the measured track, including randomized points.
            px = min(target_x, max(px + random.gauss(0, 0.30), last_x + random.uniform(0.05, 0.25)))
            last_x = px
            if not self._dispatch_mouse(
                "mouseMoved",
                px,
                py + random.gauss(0, 0.5),
                buttons=1,
            ):
                return None

        # 4. Settle on the exact endpoint (never move backwards) and release fast.
        for _ in range(random.randint(1, 2)):
            settle_x = min(target_x, max(last_x, target_x - 0.15) + random.uniform(0.0, 0.20))
            last_x = settle_x
            if not self._dispatch_mouse(
                "mouseMoved",
                settle_x,
                target_y + random.uniform(-0.20, 0.20),
                buttons=1,
            ):
                return None
            self._wait_interruptibly(random.uniform(0.008, 0.020))
        self._wait_interruptibly(random.uniform(0.05, 0.11))

        if not self._dispatch_mouse(
            "mouseReleased", target_x, target_y, buttons=0, click_count=1
        ):
            return None
        self._wait_interruptibly(random.uniform(0.10, 0.20))

        return target_x


__all__ = ["CaptchaSliderMixin"]
