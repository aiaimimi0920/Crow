import { object } from "./desktop_value.ts";
import { authTargetScope, DEFAULT_AUTH_CHALLENGE_URL, normalizeAuthChallengeUrl } from "./desktop_auth_target.ts";

export type AuthScope = "seed" | "detail";
export const scopeLabel = (scope: AuthScope): string => scope === "seed" ? "链接采集" : "详情采集";

export function authScopeState(value: unknown, scope: AuthScope): Record<string, unknown> | null {
  const status = object(object(value).status);
  const solver = object(status.captcha_solver);
  for (const value of [status.collection_scopes, solver.scopes, solver.collection_scopes]) {
    const selected = object(value)[scope];
    if (selected && typeof selected === "object" && !Array.isArray(selected)) return object(selected);
  }
  return null;
}

export function authScopeChallenge(value: unknown, scope: AuthScope): boolean | null {
  const selected = authScopeState(value, scope);
  if (!selected) return null;
  return Boolean(selected.challenge_id || selected.manual_required || selected.force_reset_required || selected.node_solver_blocked
    || (selected.paused && selected.pause_reason !== "operator")
    || ["running", "queued", "manual_required"].includes(String(selected.last_status)));
}

export function authScopeRetryBlocked(value: unknown, scope: AuthScope): boolean {
  const selected = authScopeState(value, scope);
  return selected?.node_solver_blocked === true && selected.node_solver_blocked_reason === "repeated_solver_failures";
}

type ScopeNotice = { label: string; tone: "ok" | "warn" | "bad"; note?: string };

// A challenge, its age and a pause are not by themselves a request for a human.
export function authScopeNotice(value: unknown, scope: AuthScope): ScopeNotice {
  const stage = authScopeState(value, scope);
  if (!stage) return { label: "状态未知", tone: "warn" };
  const failed = authScopeRetryBlocked(value, scope);
  if (stage.manual_required === true || stage.last_status === "manual_required" || stage.pause_reason === "manual_required") {
    const note = failed || stage.last_failure_reason === "repeated_solver_failures" ? "自动求解连续失败，请完成本阶段认证。" : undefined;
    return { label: "需要人工认证", tone: "bad", note };
  }
  if (failed) return { label: "求解连续失败", tone: "warn",
    note: "等待节点退避或认证介入；PC2 下次尝试时间尚未上报，不代表正在求解。" };
  if (stage.node_solver_blocked === true) return { label: "节点受阻", tone: "warn" };
  if (stage.paused === true && stage.pause_reason === "operator") return { label: "阶段暂停", tone: "warn" };
  if (stage.last_status === "running") return { label: "挑战处理中", tone: "warn" };
  if (stage.last_status === "queued") return { label: "排队中", tone: "warn" };
  if (stage.force_reset_required === true) return { label: "等待复核", tone: "warn" };
  if (stage.challenge_id) return { label: "已报告挑战", tone: "warn" };
  if (stage.paused === true) return { label: "阶段暂停", tone: "warn" };
  return { label: "未报告挑战", tone: "ok" };
}

export function authScopeTarget(value: unknown, scope: AuthScope, itemId: unknown = ""): string {
  const request = object(authScopeState(value, scope)?.last_request);
  const candidate = request.challenge_target_url || request.target_url || request.url;
  const normalized = candidate ? normalizeAuthChallengeUrl(candidate) : "";
  const targetScope = authTargetScope(normalized);
  if (scope === "seed") return targetScope === "seed" ? normalized : DEFAULT_AUTH_CHALLENGE_URL;
  if (targetScope === "detail") return normalized;
  return /^\d+$/.test(String(itemId)) ? `https://sf-item.taobao.com/sf_item/${itemId}.htm` : "";
}
