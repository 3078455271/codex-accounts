const state = {
    accounts: [],
    settings: null,
    status: null,
    loginJobId: null,
    loginPoller: null,
};

const els = {
    accountsTableBody: document.getElementById("accounts-table-body"),
    accountCount: document.getElementById("account-count"),
    importManagerBtn: document.getElementById("import-manager-btn"),
    fileImportInput: document.getElementById("file-import-input"),
    startLoginBtn: document.getElementById("start-login-btn"),
    refreshStatusBtn: document.getElementById("refresh-status-btn"),
    importPasteBtn: document.getElementById("import-paste-btn"),
    pasteInput: document.getElementById("paste-input"),
    importResult: document.getElementById("import-result"),
    loginJobCard: document.getElementById("login-job-card"),
    refreshLoginJobBtn: document.getElementById("refresh-login-job-btn"),
    saveSettingsBtn: document.getElementById("save-settings-btn"),
    statusRunning: document.getElementById("status-running"),
    statusRunningPids: document.getElementById("status-running-pids"),
    statusAuthEmail: document.getElementById("status-auth-email"),
    statusCurrentAccount: document.getElementById("status-current-account"),
    statusCliPath: document.getElementById("status-cli-path"),
    statusDesktopPath: document.getElementById("status-desktop-path"),
    statusAuthPath: document.getElementById("status-auth-path"),
    settingLaunchAfterSwitch: document.getElementById("setting-launch-after-switch"),
    settingRestartOnSwitch: document.getElementById("setting-restart-on-switch"),
    settingCodexLaunchPath: document.getElementById("setting-codex-launch-path"),
    settingLoginTimeout: document.getElementById("setting-login-timeout"),
    statTotalAccounts: document.getElementById("stat-total-accounts"),
    statLoginAccounts: document.getElementById("stat-login-accounts"),
    statImportAccounts: document.getElementById("stat-import-accounts"),
    statCurrentPlan: document.getElementById("stat-current-plan"),
};

async function api(url, options = {}) {
    const response = await fetch(url, {
        headers: {
            ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
            ...(options.headers || {}),
        },
        ...options,
    });
    if (!response.ok) {
        let detail = `${response.status} ${response.statusText}`;
        try {
            const data = await response.json();
            detail = data.detail || JSON.stringify(data);
        } catch (_) {
            detail = await response.text();
        }
        throw new Error(detail);
    }
    return response.json();
}

function formatDate(value) {
    if (!value) return "-";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleString("zh-CN");
}

function escapeHtml(value) {
    const div = document.createElement("div");
    div.textContent = value ?? "";
    return div.innerHTML;
}

function prettySource(source) {
    const map = {
        import: "导入",
        login: "网页登录",
    };
    return map[String(source || "").trim().toLowerCase()] || (source || "-");
}

function planClass(plan) {
    const value = String(plan || "").trim().toLowerCase();
    if (value.includes("team")) return "plan-team";
    return "plan-default";
}

function setImportResult(value) {
    if (typeof value === "string") {
        els.importResult.textContent = value;
        return;
    }
    els.importResult.textContent = JSON.stringify(value, null, 2);
}

function renderStatus() {
    const status = state.status || {};
    const pids = Array.isArray(status.pids) ? status.pids : [];
    els.statusRunning.textContent = status.running ? "运行中" : "未运行";
    els.statusRunningPids.textContent = status.running && pids.length ? `PID ${pids.join(" / ")}` : "等待检测";
    els.statusAuthEmail.textContent = status.auth_email || "暂无已同步账号";
    els.statusCurrentAccount.textContent = state.accounts.find((item) => item.current)?.email || "尚未切换";
    els.statusCliPath.textContent = status.cli_path || "-";
    els.statusDesktopPath.textContent = status.desktop_path || "-";
    els.statusAuthPath.textContent = status.auth_path || "-";
}

function renderSettings() {
    const settings = state.settings || {};
    els.settingLaunchAfterSwitch.checked = Boolean(settings.launch_codex_after_switch);
    els.settingRestartOnSwitch.checked = Boolean(settings.restart_codex_on_switch);
    els.settingCodexLaunchPath.value = settings.codex_launch_path || "";
    els.settingLoginTimeout.value = Number(settings.login_timeout_seconds || 600);
}

function renderSummary() {
    const total = state.accounts.length;
    const loginCount = state.accounts.filter((item) => String(item.source || "").toLowerCase() === "login").length;
    const importCount = state.accounts.filter((item) => String(item.source || "").toLowerCase() === "import").length;
    const current = state.accounts.find((item) => item.current);
    const plan = current ? String(current.plan_type || "free").toUpperCase() : "NONE";

    els.statTotalAccounts.textContent = String(total);
    els.statLoginAccounts.textContent = String(loginCount);
    els.statImportAccounts.textContent = String(importCount);
    els.statCurrentPlan.textContent = plan;
}

function renderAccounts() {
    els.accountCount.textContent = `${state.accounts.length} 个账号`;
    if (!state.accounts.length) {
        els.accountsTableBody.innerHTML = '<tr><td colspan="7" class="empty-row">暂无账号，先导入或网页登录新增一个。</td></tr>';
        return;
    }

    els.accountsTableBody.innerHTML = state.accounts.map((account) => {
        const stateBadge = account.current
            ? '<span class="badge current">当前使用</span>'
            : '<span class="badge idle">可切换</span>';

        return `
            <tr>
                <td>
                    <div class="account-primary">${escapeHtml(account.label || "-")}</div>
                    <span class="account-secondary">#${escapeHtml(String(account.id || "-"))}</span>
                </td>
                <td>
                    <span class="email-pill">${escapeHtml(account.email || "-")}</span>
                </td>
                <td>
                    <span class="plan-pill ${planClass(account.plan_type)}">${escapeHtml(String(account.plan_type || "free").toUpperCase())}</span>
                </td>
                <td>
                    <span class="source-pill">${escapeHtml(prettySource(account.source))}</span>
                </td>
                <td>
                    <div class="refresh-copy">${escapeHtml(formatDate(account.last_refresh || account.updated_at))}</div>
                </td>
                <td>${stateBadge}</td>
                <td>
                    <div class="action-row">
                        <button class="btn-switch" data-action="switch" data-id="${account.id}">切换</button>
                        <button class="btn-refresh" data-action="refresh" data-id="${account.id}">刷新</button>
                        <button class="btn-delete" data-action="delete" data-id="${account.id}">删除</button>
                    </div>
                </td>
            </tr>
        `;
    }).join("");
}

function renderLoginJob(job) {
    if (!job) {
        els.loginJobCard.classList.add("empty");
        els.loginJobCard.innerHTML = "<p>尚未启动登录任务。</p>";
        return;
    }

    els.loginJobCard.classList.remove("empty");
    const logs = (job.logs || []).slice(-8).map((line) => `<div>${escapeHtml(line)}</div>`).join("");
    const accountLine = job.account ? `<div><strong>已保存账号:</strong> ${escapeHtml(job.account.email)}</div>` : "";
    const urlLine = job.auth_url
        ? `<div><strong>认证链接:</strong> <a href="${escapeHtml(job.auth_url)}" target="_blank">${escapeHtml(job.auth_url)}</a></div>`
        : "";

    els.loginJobCard.innerHTML = `
        <div><strong>状态:</strong> ${escapeHtml(job.status)}</div>
        <div><strong>说明:</strong> ${escapeHtml(job.message || "-")}</div>
        ${accountLine}
        ${urlLine}
        <div><strong>开始时间:</strong> ${escapeHtml(formatDate(job.started_at))}</div>
        <div><strong>最后更新:</strong> ${escapeHtml(formatDate(job.updated_at))}</div>
        <div class="result-box">${logs || "等待日志..."}</div>
    `;
}

async function loadOverview() {
    const payload = await api("/api/overview");
    state.accounts = payload.accounts || [];
    state.settings = payload.settings || {};
    state.status = payload.status || {};
    renderSummary();
    renderAccounts();
    renderSettings();
    renderStatus();
}

async function refreshStatus() {
    state.status = await api("/api/system/status");
    renderStatus();
}

async function importManagerAccounts() {
    setImportResult("正在导入本机账号库...");
    try {
        const result = await api("/api/import/manager", { method: "POST" });
        setImportResult(result);
        await loadOverview();
    } catch (error) {
        setImportResult(error.message);
    }
}

async function importFromFile(file) {
    const form = new FormData();
    form.append("file", file);
    setImportResult(`正在导入文件 ${file.name}...`);
    try {
        const result = await api("/api/import/file", { method: "POST", body: form });
        setImportResult(result);
        await loadOverview();
    } catch (error) {
        setImportResult(error.message);
    }
}

async function importFromPaste() {
    const content = els.pasteInput.value.trim();
    if (!content) {
        setImportResult("请先粘贴 JSON 或 JSONL");
        return;
    }
    setImportResult("正在解析并导入...");
    try {
        const result = await api("/api/import/paste", {
            method: "POST",
            body: JSON.stringify({ content, overwrite: true }),
        });
        setImportResult(result);
        await loadOverview();
    } catch (error) {
        setImportResult(error.message);
    }
}

async function switchAccount(accountId) {
    setImportResult(`正在切换账号 #${accountId}...`);
    try {
        const result = await api(`/api/accounts/${accountId}/switch`, { method: "POST" });
        setImportResult(result);
        await loadOverview();
    } catch (error) {
        setImportResult(error.message);
    }
}

async function refreshAccount(accountId) {
    setImportResult(`正在刷新账号 #${accountId} token...`);
    try {
        const result = await api(`/api/accounts/${accountId}/refresh`, { method: "POST" });
        setImportResult(result);
        await loadOverview();
    } catch (error) {
        setImportResult(error.message);
    }
}

async function deleteAccount(accountId) {
    if (!window.confirm("确认删除这个账号吗？")) return;
    try {
        await api(`/api/accounts/${accountId}`, { method: "DELETE" });
        await loadOverview();
    } catch (error) {
        setImportResult(error.message);
    }
}

async function saveSettings() {
    const payload = {
        launch_codex_after_switch: els.settingLaunchAfterSwitch.checked,
        restart_codex_on_switch: els.settingRestartOnSwitch.checked,
        codex_launch_path: els.settingCodexLaunchPath.value.trim() || null,
        storage_encryption: "dpapi",
        login_timeout_seconds: Number(els.settingLoginTimeout.value || 600),
    };
    try {
        state.settings = await api("/api/settings", {
            method: "POST",
            body: JSON.stringify(payload),
        });
        setImportResult("设置已保存");
    } catch (error) {
        setImportResult(error.message);
    }
}

async function startLogin() {
    try {
        const job = await api("/api/login/start", { method: "POST" });
        state.loginJobId = job.id;
        renderLoginJob(job);
        startPollingLoginJob();
    } catch (error) {
        setImportResult(error.message);
    }
}

async function pollLoginJob() {
    if (!state.loginJobId) return;
    try {
        const job = await api(`/api/login/jobs/${state.loginJobId}`);
        renderLoginJob(job);
        if (["completed", "failed"].includes(job.status)) {
            stopPollingLoginJob();
            await loadOverview();
        }
    } catch (error) {
        stopPollingLoginJob();
        setImportResult(error.message);
    }
}

function startPollingLoginJob() {
    stopPollingLoginJob();
    state.loginPoller = window.setInterval(pollLoginJob, 1500);
    pollLoginJob();
}

function stopPollingLoginJob() {
    if (state.loginPoller) {
        window.clearInterval(state.loginPoller);
        state.loginPoller = null;
    }
}

function bindEvents() {
    els.importManagerBtn.addEventListener("click", importManagerAccounts);
    els.fileImportInput.addEventListener("change", (event) => {
        const file = event.target.files?.[0];
        if (file) {
            importFromFile(file);
            event.target.value = "";
        }
    });
    els.importPasteBtn.addEventListener("click", importFromPaste);
    els.refreshStatusBtn.addEventListener("click", refreshStatus);
    els.saveSettingsBtn.addEventListener("click", saveSettings);
    els.startLoginBtn.addEventListener("click", startLogin);
    els.refreshLoginJobBtn.addEventListener("click", pollLoginJob);
    els.accountsTableBody.addEventListener("click", (event) => {
        const target = event.target.closest("button[data-action]");
        if (!target) return;
        const accountId = Number(target.dataset.id || 0);
        const action = target.dataset.action;
        if (action === "switch") switchAccount(accountId);
        if (action === "refresh") refreshAccount(accountId);
        if (action === "delete") deleteAccount(accountId);
    });
}

document.addEventListener("DOMContentLoaded", async () => {
    bindEvents();
    await loadOverview();
    renderLoginJob(null);
});
