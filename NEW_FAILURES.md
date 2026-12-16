# NEW_FAILURES — captcha solver 4 项修复引入的测试失败清单

- 命令：`venv/Scripts/python.exe -m pytest tools/test/ -q -k "captcha or nc_retry or solver or slider or drag"`
- 修复版（工作树含 4 项修复）：**68 failed** / 3383 passed
- 基线（stash `src/captcha_slider.py src/captcha_orchestration.py src/captcha_nc_retry.py` 后）：**28 failed**
- diff 结果：**新增失败 40 个，基线失败全部保留（0 个被修复顺带解决）**
- 基线 28 个多为其他工作流脏改动（test_server_native_imports ×8、test_server_solver_logging、test_server_collection_api_status::test_run_solver_manual_required_flag_preserves_retry_request、test_pc2_solver_defaults ×2、test_live_batch_smoke、test_captcha_target_logging ×2、test_captcha_release_hold ×5、test_captcha_linux_motion ×1、test_captcha_verification_probe_failure 等），与本次修复无关。

## 根因总结

**唯一共同根因 = 修复 (2)**：`captcha_orchestration.py:279`（Step 3）在**每次拖拽派发前**调用 `self._remember_pre_drag_href()`，其内部经 `_send_cdp` 通道发送 `Runtime.evaluate('location.href', returnByValue=True)`（slider.py:484）。测试断言因此被三类破坏：

| 类别 | 表现 | 数量 |
|---|---|---|
| A1. `assert_not_called()` 被命中 | 被 mock 的 `_send_cdp`/evaluate 通道多出 1~2 次 `call('Runtime.evaluate', {'expression': 'location.href', 'returnByValue': True})` | 34 |
| A2. 调用计数断言 +1/+2 | `call_count == 2` 实得 3；replay 场景因重拖再次 remember 而 +2（实得 4） | 5 |
| A3. 脚本化响应队列错位 | sock 按序回放预置 reply，多出的 evaluate 消费掉一条，后续读到的响应整体前移 | 1 |

**修复 (1)(3)(4) 无直接测试断言**：
- (1) `_verify_success` 双信号：tools/test/ 无任何测试引用 `nc_gone_success` / `_last_pre_drag_href`。
- (3) `_nc_retry_replay_limit` 默认 2→4：唯一断言该方法的 `test_project_environment_captcha.py:60` 用 env `SOLVER_NC_RETRY_REPLAYS=3` 覆盖，不受默认值影响；其余测试均显式传 `nc_retry_replay_limit=`。
- (4) `_do_drag` → `_dispatch_drag_path` 重构：测试均 mock `_do_drag` 本身，内部拆分不可见；`WebSocketTimeoutException` 重试包装未被现有用例触发。

## 新增失败逐条清单（40 条）

### A1 — assert_not_called 被多出的 location.href evaluate 命中（34 条）

1. `test_captcha_failed_retry_transition.py::test_failed_retry_can_finish_with_fresh_authenticated_proof[False]` — Called 1 times
2. `test_captcha_failed_retry_transition.py::test_failed_retry_can_finish_with_fresh_authenticated_proof[True]` — Called 1 times
3. `test_captcha_nc_retry_reappeared.py::test_solve_revalidates_reappeared_slider_without_another_retry_click[False]` — Called 2 times（重验+重拖路径 remember 两次）
4. `test_captcha_nc_retry_reappeared.py::test_solve_revalidates_reappeared_slider_without_another_retry_click[True]` — Called 2 times（同上）
5. `test_captcha_nc_retry_stop.py::test_stop_during_retry_loading_wait_never_starts_more_input[False-cancelled]` — Called 1 times
6. `test_captcha_nc_retry_stop.py::test_stop_during_retry_loading_wait_never_starts_more_input[False-deadline_exceeded]` — Called 1 times
7. `test_captcha_nc_retry_stop.py::test_stop_during_retry_loading_wait_never_starts_more_input[True-cancelled]` — Called 1 times
8. `test_captcha_nc_retry_stop.py::test_stop_during_retry_loading_wait_never_starts_more_input[True-deadline_exceeded]` — Called 1 times
9. `test_captcha_nc_retry_target_binding.py::test_full_solve_does_not_replay_or_reload_a_foreign_recovered_slider[interactive]` — Called 1 times
10. `test_captcha_nc_retry_target_binding.py::test_full_solve_does_not_replay_or_reload_a_foreign_recovered_slider[complete]` — Called 1 times
11. `test_captcha_nc_retry_uncertain.py::test_solve_classifies_uncertain_reset_without_more_clicks_or_drags[summary0-cdp_unavailable]` — Called 1 times
12. `test_captcha_nc_retry_uncertain.py::test_solve_classifies_uncertain_reset_without_more_clicks_or_drags[summary1-challenge_loading]` — Called 1 times
13. `test_captcha_post_preflight_readiness.py::test_single_attempt_solve_waits_for_post_preflight_slider_without_reloading[False]` — Called 1 times
14. `test_captcha_post_preflight_readiness.py::test_single_attempt_solve_waits_for_post_preflight_slider_without_reloading[True]` — Called 1 times
15. `test_captcha_solve_loading_transition.py::test_loading_after_retry_replay_is_not_immediately_reported_failed` — Called 1 times
16. `test_captcha_solve_loading_transition.py::test_loading_can_reveal_slider_without_reloading_or_extra_drag` — Called 1 times
17. `test_captcha_verification_fastpath.py::test_full_solve_reads_ready_success_before_live_settle[False]` — Called 1 times
18. `test_captcha_verification_fastpath.py::test_full_solve_reads_ready_success_before_live_settle[True]` — Called 1 times
19–34. `test_captcha_unconfirmed_os_execution.py::test_uncertain_native_input_stops_without_refresh_or_more_input`（16 条，`window_focus_failed/mouse_drag_exception/screen_mapping_exception/screen_mapping_unavailable/screen_mapping_unverified/screen_mapping_target_changed/os_cursor_position_unverified/os_button_state_unverified` × attempts∈{1,3}）— 断言循环里 `_send_cdp` 等 `assert_not_called()`，被 location.href evaluate 命中（实测 traceback：`Calls: [call('Runtime.evaluate', {'expression': 'location.href', 'returnByValue': True})]`）

### A2 — 调用计数断言偏移（5 条）

35. `test_captcha_navigation_evidence.py::test_real_post_drag_and_retry_preclick_emissions_do_not_bypass_binding` — `solver._send_cdp.call_count == 2` 实得 3（+1，remember 一次）
36. `test_captcha_replay_connection.py::test_replay_keeps_owned_navigation_socket_and_revalidates_geometry[before_drag]` — 3 == 2（+1）
37. `test_captcha_replay_connection.py::test_replay_keeps_owned_navigation_socket_and_revalidates_geometry[after_drag]` — 4 == 2（+2：拖拽 remember + replay 重拖再 remember）
38. `test_captcha_replay_connection.py::test_replay_keeps_owned_navigation_socket_and_revalidates_geometry[after_retry]` — 4 == 2（+2，同上）
39. `test_captcha_verification_probe_failure.py::test_real_missing_cdp_response_ends_solve_after_original_poll_budget` — 8 == 7（+1，轮询/消息预算计数被 remember 占用一次）

### A3 — 脚本化响应队列错位（1 条）

40. `test_captcha_loading_probe_deadline.py::test_loading_timeout_full_solve_defers_without_additional_recovery_or_input[post_drag]` — 预期 `last_failure_reason == 'challenge_loading'`（now==108、sock.messages==3），实得 `'slider_not_found'`。原因：fixture 预置 reply 队列 `[(0,reply1 LOADING),(4,reply2 LOADING),(4,reply3 SLIDER)]` 按消息顺序消费；post_drag 阶段拖拽前的 remember 多发一条 evaluate 消费掉 reply1，后续读取整体前移，verification 读到错误响应，流程分支改变。

## 修复建议方向（供后续步骤）

- A1/A2/A3 均为测试侧兼容问题：让测试的 mock 通道容忍/忽略 `expression == 'location.href'` 的 remember 调用（过滤后计数），或脚本化队列按需补一条 location.href 响应；不建议为此回退修复 (2)。
- 若选择实现侧收窄：`_remember_pre_drag_href` 仅在「拖拽将真实派发（非 mock 通道）」时执行不可行——测试以 `_send_cdp` 为观测通道，故测试侧过滤是更稳妥路径。
## 步骤 2 处置记录（2026-12-16）

**判定**：40 条全部属「预期行为变化」——修复 (2) 在拖拽前多发一次 best-effort `location.href` CDP 快照（`_remember_pre_drag_href`，src/captcha_slider.py:494），src 行为不回退，仅改测试适配。

**处置方式（按类别）**：

- **A1（34 条）**：`assert_not_called()` → 过滤后断言 `not non_href_cdp_calls(solver._send_cdp)`；`non_href_cdp_calls` 定义于 test_captcha_solve_loading_transition.py（排除 `expression == 'location.href'` 的调用）。unconfirmed_os_execution 的 16 条另将 `solver._send_cdp` 移出「不得调用」名单，循环后统一加过滤断言。
- **A2（5 条）**：`call_count == N` → `len(non_href_cdp_calls(...)) == N`（navigation_evidence ×2、verification_probe_failure ×1）；replay_connection ×3 的 send mock 增加分支：`location.href` 表达式返回 CHALLENGE 摘要且不计入 geometry_reads 计数。
- **A3（1 条，post_drag）**：初版在 reply 队列头部 insert 一条 href 应答帧仍失败（`slider_not_found`、now=108.25）。经 pytest 插件逐帧追踪定位根因：**`_send_cdp` 按请求 id 匹配响应，id 不匹配的消息被当作事件丢弃后继续 recv**——insert 帧 `id: 0` 与首个请求 `id: 1` 不匹配，remember 的 recv 二次弹掉了 reply1（LOADING），后续摘要读取整体错位。最终修复：href 帧用 `id: 1`，其余帧以 `first_id = len(frames) + 1` 顺延（2/3/4）；消息计数断言改为 `3 + int(stage == "post_drag")`。单测通过：`challenge_loading`、now==108、4 条消息（href id=1 + 摘要 id=2/3/4）。

**验证**：`venv/Scripts/python.exe -m pytest tools/test/ -q -k "captcha or nc_retry or solver or slider or drag"` → **28 failed, 3423 passed, 1 skipped**（2026-12-16）。28 条均为基线既有失败（drag_phases ×5、linux_motion ×3、release_hold ×5、target_logging ×2、live_batch_smoke、pc2_solver_defaults ×2、server_collection_api_status、server_native_imports ×8、server_solver_logging），40 条清单中的用例全部消失：**失败数 28 ≤ 基线 28，新增失败 0**。

**清理**：删除调试产物 tools/test/_debug_post_drag.py、tools/test/_dbg_plugin.py；loading_probe_deadline 测试内临时打印已移除。

**改动文件**：仅 tools/test/ 下 14 个测试文件 + NEW_FAILURES.md；src/ 三个文件（captcha_slider.py、captcha_orchestration.py、captcha_nc_retry.py）保持步骤 1 的修复实现不动。
