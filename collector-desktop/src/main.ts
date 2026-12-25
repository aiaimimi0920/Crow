import "./styles.css";
import { registerActions } from "./desktop_actions.ts";
import { AUTO_REFRESH_INTERVAL_MS, REGION_REFRESH_INTERVAL_MS } from "./desktop_config.ts";
import { isCollectionStage, type RefreshOptions } from "./desktop_collection_contract.ts";
import { errorMessage } from "./desktop_value.ts";
import {
  defaultBrowserApiBase,
  state,
} from "./desktop_state.ts";
import { startupApiBase, CONFIGURATION_ERROR } from "./desktop_startup_config.ts";
import { isConfigurationBlocked, setConfigurationBlocked } from "./desktop_http.ts";
import { tryInvoke } from "./desktop_native.ts";
import { mountTemplate } from "./desktop_template.ts";
import { initializeShell } from "./desktop_shell.ts";
import { $, formatRefreshTime, setAutoRefreshStatus, setDetailActionStatus, setDetailBusy, showManagedDialog } from "./desktop_shared.ts";
import { escapeHtml as esc } from "./desktop_dom.ts";
import { hideDetailPanel, invalidateItems, loadItems, loadOverview, requestReanalysis, startManualEdit, cancelManualEdit, submitManualUpdate } from "./desktop_collection_views.ts";
import { hasRegionCatalog, invalidateRegions, loadRegions, resetSelectedRegionLinks } from "./desktop_regions.ts";
import { resetAuthChallenge, openAuthChallenge, reloadAuthChallenge, resumeAfterAuthChallenge } from "./desktop_auth.ts";
import { initializeRuntimeControls, toggleRuntimePause, requestEngineRestart } from "./desktop_runtime_controls.ts";
import { resetOverviewHistory } from "./desktop_overview.ts";
import { initializeSettings } from "./desktop_settings.ts";
import { initializeOperations, failOperations, resetOperations } from "./desktop_operations.ts";

mountTemplate();
const resetRuntimeSettings = initializeSettings(() => state.apiBase, showManagedDialog);
initializeShell(() => {
  if (!isConfigurationBlocked() && (!state.lastItemsRefreshAt ||
    Date.now() - state.lastItemsRefreshAt.getTime() >= AUTO_REFRESH_INTERVAL_MS)) void refreshCollection(false);
});
initializeRuntimeControls({ apiBase: () => state.apiBase, reload: reloadAll, showDialog: showManagedDialog });
initializeOperations({ refresh: reloadAll, pause: toggleRuntimePause, restart: requestEngineRestart, auth: openAuthChallenge });
const collectionVisible = () => !$("collectionPage").classList.contains("hidden");
const regionsVisible = () => collectionVisible() && !$("regionFilters").classList.contains("hidden");
$("toggleRegions").addEventListener("click", () => {
  const collapsed = $("regionFilters").classList.toggle("hidden");
  $("toggleRegions").setAttribute("aria-expanded", String(!collapsed));
  $("regionToggleLabel").textContent = collapsed ? "筛选地区" : "收起筛选";
  if (!collapsed && !isConfigurationBlocked() && (!state.lastRegionRefreshAt ||
    Date.now() - state.lastRegionRefreshAt.getTime() >= REGION_REFRESH_INTERVAL_MS)) void refreshRegionPanel(false);
});

export async function reloadAll(options: RefreshOptions = {}): Promise<void> {
  const silent = Boolean(options && options.silent);
  if (state.refreshInFlight) {
    if (!silent) {
      setAutoRefreshStatus("刷新已在进行中");
    }
    return;
  }
  state.refreshInFlight = true;
  const requestId = ++state.refreshRequestId;
  const apiBase = state.apiBase;
  const current = () => requestId === state.refreshRequestId && apiBase === state.apiBase;
  $<HTMLButtonElement>("refresh").disabled = true;
  $("refreshLabel").textContent = "刷新中…";
  $<HTMLButtonElement>("operationsRefresh").disabled = true;
  setAutoRefreshStatus(silent ? "自动刷新中..." : "刷新中...");
  if (collectionVisible()) void refreshCollection(!silent);
  try {
    if (await loadOverview() === false || !current()) return;
    state.lastRefreshAt = new Date();
    setAutoRefreshStatus(`最后刷新 ${formatRefreshTime(state.lastRefreshAt)} · 每 60 秒自动刷新`);
  } catch (error) {
    if (!current()) return;
    failOperations();
    $("connectionStatus").innerHTML = `<span class="error">连接失败：${esc(errorMessage(error))}。请确认 crow-api 在 ${esc(state.apiBase)} 运行。</span>`;
    if (!state.lastOverview) {
      $("cards").innerHTML = '<div class="empty-state error">运行指标读取失败，等待重新连接。</div>';
    }
    setAutoRefreshStatus(`刷新失败；每 60 秒自动重试`);
    $("overviewNotice").textContent = state.lastOverview
      ? "连接或数据读取失败；运行指标保留上次快照，不代表当前实时状态。"
      : "尚未读取到运行状态。请检查 API 地址，恢复连接后刷新。";
    $("overviewNotice").classList.remove("hidden");
  } finally {
    if (current()) {
      state.refreshInFlight = false;
      $<HTMLButtonElement>("refresh").disabled = false;
      $("refreshLabel").textContent = "刷新数据";
      $<HTMLButtonElement>("operationsRefresh").disabled = false;
    }
  }
}

async function refreshList() {
  if (state.selectedLocationCode && !hasRegionCatalog() && !(await checkedRegions())) return;
  try { await loadItems(); } catch { /* The list keeps its own error state. */ }
}

async function checkedRegions(): Promise<boolean> {
  const stage = state.stage, base = state.apiBase;
  const task = loadRegions({ silent: true });
  const revision = state.regionsRequestId;
  const ok = await task;
  if (!ok && revision === state.regionsRequestId && stage === state.stage && base === state.apiBase && !state.lastRegionRefreshAt) {
    invalidateItems("尚未核实本阶段的地区，刷新地区后再读取商品。");
  }
  return ok;
}

async function refreshRegionPanel(silent: boolean) {
  const district = state.selectedLocationCode;
  const needsList = Boolean(district && !state.lastRegionRefreshAt);
  if (await loadRegions({ silent }) && (needsList || district && !state.selectedLocationCode)) await refreshList();
}

async function refreshCollection(refreshRegions: boolean) {
  if (refreshRegions && (regionsVisible() || state.selectedLocationCode)) {
    if (state.selectedLocationCode) {
      if (!await checkedRegions()) return;
    } else void loadRegions({ silent: true });
  }
  await refreshList();
}

async function runDetailAction(action: () => void | Promise<void>): Promise<void> {
  const requestId = state.detailRequestId;
  setDetailBusy(true);
  try { await action(); }
  catch (error) {
    if (requestId === state.detailRequestId) setDetailActionStatus(`操作失败：${errorMessage(error)}`, "bad");
  } finally {
    if (requestId === state.detailRequestId) setDetailBusy(false);
  }
}

async function reloadAfterDetailAction({ requestId, includeOverview = false }: { requestId: number; includeOverview?: boolean }): Promise<void> {
  try {
    if (includeOverview) await loadOverview();
    await loadItems();
  } catch (error) {
    if (requestId === state.detailRequestId) setDetailActionStatus(`操作已提交，但状态刷新失败：${errorMessage(error)}。请刷新查看，不必重复提交。`, "warn");
  }
}

registerActions({
  hideDetailPanel,
  invalidateItems,
  loadItems: refreshList,
  loadOverview,
  openAuthChallenge,
  reloadAll,
  reloadAfterDetailAction,
  toggleRuntimePause,
  requestEngineRestart,
});

document.querySelectorAll<HTMLButtonElement>("button[data-stage]").forEach((button) =>
  button.addEventListener("click", async () => {
    if (!isCollectionStage(button.dataset.stage) || button.dataset.stage === state.stage) return;
    document.querySelectorAll("button[data-stage]").forEach((candidate) => {
      candidate.classList.remove("active");
      candidate.setAttribute("aria-pressed", "false");
    });
    button.classList.add("active");
    button.setAttribute("aria-pressed", "true");
    state.stage = button.dataset.stage;
    hideDetailPanel();
    invalidateRegions();
    invalidateItems("正在读取本阶段商品...");
    await refreshCollection(true);
  }),
);

async function goToPage(offset: number) {
  if (state.selectedItemId && !state.editingAnalysis) hideDetailPanel();
  state.offset = offset;
  document.querySelector(".table-wrap")?.scrollTo(0, 0);
  await refreshList();
}
$("limit").addEventListener("change", () => {
  state.limit = Number($<HTMLSelectElement>("limit").value);
  void goToPage(0);
});
$("refresh").addEventListener("click", () => void reloadAll());
$("prev").addEventListener("click", () => void goToPage(Math.max(0, state.offset - state.limit)));
$("next").addEventListener("click", () => { if (state.hasMore) void goToPage(state.offset + state.limit); });
$("applyApiBase").addEventListener("click", async () => {
  hideDetailPanel();
  setConfigurationBlocked(false);
  state.apiBase = $<HTMLInputElement>("apiBase").value.trim() || defaultBrowserApiBase();
  state.selectedProvince = "";
  state.selectedCity = "";
  state.selectedLocationCode = "";
  invalidateRegions();
  state.lastOverview = null;
  state.refreshRequestId += 1;
  state.refreshInFlight = false;
  state.overviewRequestId += 1;
  invalidateItems("正在读取新地址的商品...");
  $("cards").innerHTML = '<div class="empty-state">正在读取运行与采集指标...</div>';
  resetOverviewHistory();
  resetOperations();
  $<HTMLInputElement>("restartToken").value = "";
  resetRuntimeSettings();
  resetAuthChallenge();
  await reloadAll();
});
function closeDetail() {
  const selected = document.querySelector<HTMLElement>("tr.item-row.selected");
  hideDetailPanel();
  (selected ?? document.querySelector<HTMLElement>(".table-wrap"))?.focus();
}
$("closeDetail").addEventListener("click", closeDetail);
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || event.defaultPrevented || !collectionVisible() || !state.selectedItemId
    || state.editingAnalysis || document.querySelector("dialog[open], dialog.open")) return;
  event.preventDefault();
  closeDetail();
});
$("reanalysisButton").addEventListener("click", () => runDetailAction(requestReanalysis));
$("editButton").addEventListener("click", () => runDetailAction(async () => {
  if (state.editingAnalysis) {
    await cancelManualEdit();
  } else {
    startManualEdit();
  }
}));
$("manualUpdateButton").addEventListener("click", () => runDetailAction(submitManualUpdate));
$("authChallengeReload").addEventListener("click", () => reloadAuthChallenge());
$("authChallengeEdge").addEventListener("click", () => reloadAuthChallenge("edge"));
$("authChallengeResume").addEventListener("click", resumeAfterAuthChallenge);
$("refreshRegions").addEventListener("click", () => refreshRegionPanel(false));
$("resetRegionLinks").addEventListener("click", resetSelectedRegionLinks);

const initialConfig = await startupApiBase(() => tryInvoke("default_api_base"), defaultBrowserApiBase);
state.apiBase = initialConfig.apiBase;
$<HTMLInputElement>("apiBase").value = state.apiBase;
setConfigurationBlocked(initialConfig.blocked);
resetRuntimeSettings(true);
if (initialConfig.blocked) {
  $("connectionStatus").textContent = CONFIGURATION_ERROR;
  setAutoRefreshStatus("配置冲突，自动请求已暂停");
} else {
  await reloadAll();
}
const isWindowHidden = (): boolean => typeof document !== "undefined" && document.hidden === true;
setInterval(() => { if (!isConfigurationBlocked() && !isWindowHidden()) void reloadAll({ silent: true }); }, AUTO_REFRESH_INTERVAL_MS);
setInterval(() => { if (!isConfigurationBlocked() && !isWindowHidden() && regionsVisible()) void refreshRegionPanel(true); }, REGION_REFRESH_INTERVAL_MS);
document.addEventListener("visibilitychange", () => {
  if (!isWindowHidden() && !isConfigurationBlocked()) {
    const stale = !state.lastRefreshAt || Date.now() - state.lastRefreshAt.getTime() >= AUTO_REFRESH_INTERVAL_MS;
    if (stale) void reloadAll({ silent: true });
  }
});
