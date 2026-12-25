import { defaultBrowserApiBase } from "./desktop_state.ts";
import { element } from "./desktop_dom.ts";
import { operationsTemplate } from "./desktop_operations.ts";
import { settingsDialogs, settingsTemplate } from "./desktop_settings_template.ts";

export function mountTemplate() {
  const app = element("app");
  app.innerHTML = `
  <div class="app-shell" id="appShell">
    <aside class="app-rail" id="appRail" aria-label="采集导航">
      <div class="brand" data-window-drag>
        <button id="toggleSidebar" class="shell-rail-toggle" aria-label="收起侧栏" aria-expanded="true" aria-controls="appRail" title="收起侧栏"><span data-icon="sidebar"></span><span class="brand-mark toggle-mark" aria-hidden="true"></span></button>
        <span class="brand-mark product-mark" aria-hidden="true"></span><strong class="product-name">Crow</strong>
      </div>
      <nav class="stage-nav" aria-label="主导航">
        <button id="openCollection" class="active" aria-label="采集" title="采集" aria-pressed="true" aria-controls="collectionPage"><span data-icon="links"></span><span class="nav-label">采集</span></button>
        <button id="openOperations" aria-label="运维" title="运维" aria-pressed="false" aria-controls="operationsPage"><span data-icon="operations"></span><span class="nav-label">运维</span></button>
      </nav>
      <div class="rail-footer">
        <button id="openSettings" aria-label="设置" title="设置" aria-pressed="false" aria-controls="settingsPage"><span data-icon="settings"></span><span class="nav-label">设置</span></button>
      </div>
    </aside>
    <div class="app-workspace">
      <header class="app-topbar">
        <div class="titlebar-drag" data-window-drag>
          <button id="closeSettings" class="window-control hidden" aria-label="返回采集" title="返回采集"><span data-icon="back"></span></button>
          <div class="page-heading" id="collectionHeading">
            <h1 id="workspaceTitle">采集浏览</h1>
            <span class="status-line" id="autoRefreshStatus" role="status">每 60 秒自动刷新</span>
            <button id="refresh" class="primary-button"><span data-icon="refresh"></span><span id="refreshLabel">刷新数据</span></button>
          </div>
          <div class="page-heading hidden" id="operationsHeading">
            <h1 id="operationsTitle" tabindex="-1">运维观察台</h1>
            <span class="status-line">刷新不触发 solver 或模型探测</span>
            <button id="operationsRefresh" class="primary-button"><span data-icon="refresh"></span>刷新状态</button>
          </div>
          <div class="page-heading hidden" id="settingsHeading"><h1 id="settingsTitle" tabindex="-1">设置</h1></div>
        </div>
        <div class="window-controls">
          <button class="window-control hidden" data-window-command="minimize" aria-label="最小化" title="最小化"><span data-icon="minimize"></span></button>
          <button class="window-control hidden" data-window-command="maximize" aria-label="最大化或还原" title="最大化或还原"><span data-icon="maximize"></span></button>
          <button class="window-control window-close hidden" data-window-command="close" aria-label="关闭窗口" title="关闭窗口"><span data-icon="close"></span></button>
        </div>
      </header>
      <main>
    <div id="shellNotice" class="overview-notice hidden" role="alert"></div>
    <div id="overviewNotice" class="overview-notice hidden" role="alert"></div>
    <div id="collectionPage">
    <section class="cards" id="cards" aria-label="运行与采集指标"><div class="empty-state">正在读取运行与采集指标...</div></section>
    <section class="panel collection-workspace" id="collectionWorkspace" aria-labelledby="workspaceTitle">
    <section class="region-panel" aria-label="筛选商品">
      <div class="region-header">
        <div class="collection-stage-tabs" role="group" aria-label="完成阶段筛选">
          <button data-stage="links" class="active" aria-pressed="true" aria-controls="contentLayout" title="已采集链接，尚未采集详情"><span data-icon="links"></span>已采链接</button>
          <button data-stage="details" aria-pressed="false" aria-controls="contentLayout" title="已采集详情，尚未完成分析"><span data-icon="details"></span>已采详情</button>
          <button data-stage="analysis" aria-pressed="false" aria-controls="contentLayout" title="已完成分析"><span data-icon="analysis"></span>已分析</button>
        </div>
        <div class="region-actions">
          <span class="status-line" id="regionSelection" role="status">全部地区</span>
          <button id="toggleRegions" aria-expanded="false" aria-controls="regionFilters"><span data-icon="filter"></span><span id="regionToggleLabel">筛选地区</span></button>
        </div>
      </div>
      <div id="regionFilters" class="hidden">
      <div class="region-level">
        <div class="region-level-title">省份</div>
        <div class="region-tabs" id="provinceTabs"></div>
      </div>
      <div class="region-level">
        <div class="region-level-title">城市</div>
        <div class="region-tabs" id="cityTabs"></div>
      </div>
      <div class="region-level">
        <div class="region-level-title">区县</div>
        <div class="region-tabs" id="districtTabs"></div>
      </div>
      <div class="region-actions region-tools">
        <span class="status-line" id="regionRefreshStatus" role="status">每 10 分钟自动刷新所在地状态</span>
        <button id="refreshRegions" aria-label="刷新地区" title="刷新地区"><span data-icon="refresh"></span></button>
        <button id="resetRegionLinks" class="danger-button hidden">重置本地区链接采集</button>
      </div>
      </div>
    </section>
    <div class="toolbar list-toolbar">
      <span class="status-line" id="listStatus" role="status"></span>
      <div class="pager">
        <label>每页 <select id="limit"><option selected>10</option><option>20</option><option>50</option></select></label>
        <button id="prev" disabled>上一页</button>
        <button id="next" disabled>下一页</button>
      </div>
    </div>
    <section class="layout detail-hidden" id="contentLayout">
      <div class="table-wrap" aria-label="采集商品列表" tabindex="0">
        <table aria-label="采集商品">
          <thead><tr><th>商品编号</th><th>链接</th><th>地区</th><th>状态</th></tr></thead>
          <tbody id="items"><tr><td colspan="4" class="empty-state">正在读取商品列表...</td></tr></tbody>
        </table>
      </div>
      <aside class="panel detail hidden" id="detailPanel">
        <div class="detail-heading"><h2 id="detailTitle" tabindex="-1">已采集 HTML 文本</h2><button id="closeDetail" aria-label="关闭详情面板" title="关闭详情面板"><span data-icon="close"></span></button></div>
        <p class="status-line" id="detailHint"></p>
        <div class="detail-actions hidden" id="analysisActions">
          <span class="analysis-count" id="analysisAttemptCount">AI 分析次数：-</span>
          <button id="reanalysisButton">AI 再分析</button>
          <button id="editButton">手动编辑</button>
          <button id="manualUpdateButton" class="primary-button hidden">手动更新</button>
        </div>
        <div class="status-line" id="detailPath" role="status"></div>
        <div class="detail-action-status hidden" id="detailActionStatus" role="status" aria-live="polite"></div>
        <pre id="detailHtmlText">点击“商品详情页采集”中的任一商品查看。</pre>
        <div class="standardized-rows hidden" id="standardizedRows"></div>
      </aside>
    </section>
    </section>
    </div>
    ${operationsTemplate}
    <section class="settings-page hidden" id="settingsPage" aria-labelledby="settingsTitle">
      <section class="panel" id="connectionSettings">
        <div class="settings-heading">
          <h2><span data-icon="links"></span>连接与授权</h2>
          <span class="status-line" id="connectionStatus" role="status">正在读取 API 地址…</span>
        </div>
        <div class="connection-grid">
          <div class="api-endpoint"><label>API 地址<input id="apiBase" value="${defaultBrowserApiBase()}" /></label><button id="applyApiBase">应用地址</button></div>
          <label>安全控制地址<input id="settingsControlBase" placeholder="HTTPS 地址或本机隧道" /></label>
          <label>控制授权<input id="restartToken" type="password" autocomplete="off" placeholder="仅当前窗口有效" /></label>
        </div>
      </section>
      <section class="panel" id="runtimeSettings">${settingsTemplate}</section>
    </section>
  </main>
    </div>
  </div>
  ${settingsDialogs}
  <dialog class="auth-dialog" id="authChallengeDialog" aria-label="人工认证">
    <div class="auth-dialog-toolbar">
      <button id="authChallengeEdge" autofocus>在常用 Edge 中认证</button>
      <button id="authChallengeReload">打开专用认证浏览器</button>
      <button id="authChallengeResume" class="primary-button">已完成挑战</button>
    </div>
    <div class="status-line" id="authChallengeStatus" role="status" aria-live="polite"></div>
  </dialog>
  <dialog class="confirm-dialog" id="regionResetDialog" aria-labelledby="regionResetTitle" aria-describedby="regionResetDescription">
    <h2 id="regionResetTitle">重置地区链接采集？</h2>
    <p id="regionResetDescription"></p>
    <form method="dialog"><button value="cancel" autofocus>取消</button><button value="confirm" class="danger-button">确认重置</button></form>
  </dialog>
  <dialog class="confirm-dialog" id="engineRestartDialog" aria-labelledby="engineRestartTitle">
    <h2 id="engineRestartTitle">重启 PC2 采集引擎？</h2>
    <p>将通过 NAS 请求 PC2 重启链接、详情和分析 Worker，并继续采集。不会重启整台电脑、删除商品数据或关闭认证浏览器；尚未解决的挑战仍需认证。</p>
    <form method="dialog"><button value="cancel" autofocus>取消</button><button value="confirm" class="danger-button">确认重启</button></form>
  </dialog>
`;
}
