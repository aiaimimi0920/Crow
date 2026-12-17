from __future__ import annotations

import logging

from .captcha_cdp_command import cdp_connection_is_closed
from .captcha_dom import eval_in_all_frames
from .captcha_verification import ready_target_matches, retry_failure_is_terminal

logger = logging.getLogger("src.captcha_slider")


def _slider_uniform(low: float, high: float) -> float:
    from . import captcha_slider

    return float(captcha_slider.random.uniform(low, high))


class CaptchaSliderVerificationMixin:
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

        ret = self._send_cdp(
            "Runtime.evaluate",
            {"expression": eval_in_all_frames(js_check), "returnByValue": True},
        )

        if ret and "result" in ret and ret["result"].get("value"):
            result = ret["result"]["value"]
            log_parts = [
                f"[SOLVER] Verification: success={result.get('success')}",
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
                log_parts.extend(
                    [
                        f"mockSuccess={result.get('mockStateSuccess')}",
                        f"mockFailure={result.get('mockStateFailure')}",
                        f"mockMode={result.get('mockVerifyMode') or local_mock_mode}",
                    ]
                )
            logger.info("[SOLVER] %s", ", ".join(log_parts))
            no_error = bool(result.get("noError", not result.get("hasError")))
            if local_mock_mode:
                mock_state_success = bool(result.get("mockStateSuccess"))
                mock_state_failure = bool(result.get("mockStateFailure"))
                mock_challenge_visible = bool(result.get("mockChallengeVisible"))
                mock_status_text = str(result.get("mockStatusText") or "")
                mock_status_lower = mock_status_text.lower()
                mock_has_success_text = any(
                    keyword in mock_status_text
                    for keyword in ("验证通过", "通过验证", "验证成功", "验证已通过")
                ) or ("success" in mock_status_lower)
                mock_has_error_text = (
                    any(
                        keyword in mock_status_text
                        for keyword in ("失败", "错误", "再试")
                    )
                    or ("error" in mock_status_lower)
                    or ("fail" in mock_status_lower)
                )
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
                result.get("sliderGone") is True and result.get("challengeGone") is True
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
                    result.get("noError") is True
                    and result.get("hasError") is False
                    and result.get("sliderGone") is True
                    and result.get("challengeGone") is True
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
                    self._wait_interruptibly(_slider_uniform(1.8, 2.4))
                    if self._stop_if_cancelled() or transport_closed():
                        return False
                challenge_summary = self._page_challenge_summary()
                if transport_closed():
                    return False
                if challenge_summary.get("authenticatedPage"):
                    logger.info(
                        "[SOLVER] Auction page became accessible after drag; treating as solved."
                    )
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
                    self._wait_interruptibly(_slider_uniform(0.6, 1.1))
        return False


__all__ = ["CaptchaSliderVerificationMixin"]
