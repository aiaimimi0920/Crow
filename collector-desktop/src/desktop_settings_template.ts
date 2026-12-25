import { groups } from "./desktop_settings_contract.ts";
import { defaultsObservedAt } from "./collection_defaults.ts";

type Group = typeof groups[number];

function fields(key: Group["key"], include: (name: string) => boolean = () => true) {
  const group = groups.find((entry) => entry.key === key)!;
  return group.fields.filter((field) => include(field[0])).map((field) => {
    const attrs = field.length === 4
      ? `type="number" min="${field[2]}" max="${field[3]}" step="${field[0].endsWith("delay") ? "0.1" : "1"}"`
      : field[0] === "base_url" ? 'type="url"' : 'type="text"';
    return `<label>${field[1]}<input id="setting-${key}.${field[0]}" ${attrs} required /></label>`;
  }).join("");
}

export const settingsTemplate = `
  <div class="settings-heading">
    <h2><span data-icon="operations"></span>采集配置</h2>
    <span id="settingsConfigSource" title="默认值快照：${defaultsObservedAt}">本地默认值</span>
    <div class="settings-actions">
      <button id="settingsLoad" type="button" title="用线上生效配置填充表单">读取线上配置</button>
      <button id="settingsStatusRefresh" type="button" title="检查 PC2 应用结果，保留未提交的修改">刷新状态</button>
    </div>
  </div>
  <form id="runtimeSettingsForm">
    <fieldset id="runtimeSettingsFields">
      <section class="settings-group">
        <h3>采集并发 <small>Worker 总数不超过 16</small></h3>
        <div class="runtime-settings-grid">${fields("workers")}</div>
      </section>
      <section class="settings-group">
        <h3>AI 归档</h3>
        <div class="runtime-settings-grid ai-model-grid">
          ${fields("ai", (name) => name === "model")}
          <label>推理强度<select id="setting-ai.reasoning_effort">${["none", "minimal", "low", "medium", "high", "xhigh"].map((value) => `<option value="${value}">${value}</option>`).join("")}</select></label>
          <label class="settings-toggle"><input id="setting-ai.allow_gpt" type="checkbox" aria-describedby="gptCost" />允许使用 GPT</label>
        </div>
        <p class="status-line" id="gptCost">开启可能产生费用，不会恢复已暂停的采集。关闭后保留路由，非 GPT 模型仍需通过资格检查。</p>
      </section>
      <details id="aiConnection">
        <summary>AI 连接与密钥 <span id="settingsKeyStatus" class="status-line"></span></summary>
        <div class="runtime-settings-grid ai-connection-grid">
          ${fields("ai", (name) => name !== "model")}
          <label>AI API Key<input id="settingsAiKey" type="password" autocomplete="new-password" placeholder="留空保留，不回显，不写入草稿" /></label>
        </div>
      </details>
      <details id="collectionTuning">
        <summary>采集间隔与重试</summary>
        ${groups.filter(({ key }) => key === "intervals" || key === "retries").map((group) => `
          <section class="settings-group"><h3>${group.label}</h3>
            <div class="runtime-settings-grid tuning-grid">${fields(group.key)}</div>
          </section>`).join("")}
        <p class="status-line">人工认证失败次数阈值尚未接入，沿用现有认证策略。</p>
      </details>
    </fieldset>
    <div class="settings-footer">
      <span id="settingsStatus" class="status-line" role="status">草稿仅保存在本机，应用前将校验线上配置。</span>
      <div class="settings-actions"><button id="settingsSaveDraft" type="button">保存草稿</button><button id="settingsApply" type="submit" class="primary-button">保存并应用</button></div>
    </div>
  </form>`;

// Managed dialogs must be siblings of appShell: the shell is inert while a dialog is open.
export const settingsDialogs = `
  <dialog id="settingsApplyDialog" class="confirm-dialog settings-dialog" aria-labelledby="settingsApplyTitle">
    <h2 id="settingsApplyTitle">应用采集配置</h2><p>将用编辑内容更新 PC2，并重建受影响的 Worker，可能中断在途采集。数据库、浏览器和持久挂载不删除；失败时尝试回滚配置。</p>
    <p id="settingsApplyRevision"></p><pre id="settingsApplyChanges"></pre>
    <form method="dialog"><button value="cancel" autofocus>取消</button><button value="confirm" class="primary-button">确认应用</button></form>
  </dialog>
  <dialog id="settingsReloadDialog" class="confirm-dialog settings-dialog" aria-labelledby="settingsReloadTitle">
    <h2 id="settingsReloadTitle">读取线上配置</h2><p>用线上生效配置替换当前编辑内容和本机草稿？尚未提交的 AI 密钥也会清空。</p>
    <form method="dialog"><button value="cancel" autofocus>取消</button><button value="confirm" class="primary-button">替换</button></form>
  </dialog>`;
