let ws = null;
let isRunning = false;
let statusTimer = null;
let lastStatus = null;

// ===== 基础请求 =====

async function api(path, options = {}) {
    const method = (options.method || 'GET').toUpperCase();
    const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
    if (method !== 'GET' && method !== 'HEAD') {
        // 本机服务要求所有写操作携带该自定义头（S-2）
        headers['X-Gaojiang-Client'] = 'web';
    }
    const response = await fetch(path, {
        headers,
        ...options,
    });
    let data = {};
    try {
        data = await response.json();
    } catch (error) {
        data = { message: `服务返回异常（HTTP ${response.status}）` };
    }
    if (!response.ok) {
        const error = new Error(data.message || `请求失败（HTTP ${response.status}）`);
        error.status = response.status;
        error.code = data.code;
        error.data = data;
        throw error;
    }
    return data;
}

function setMsg(id, message, type = 'info') {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = message || '';
    el.className = `msg ${type}`;
}

function show(id, visible) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.toggle('hidden', !visible);
}

// ===== WebSocket 日志 =====

function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(`${protocol}//${window.location.host}/ws`);

    ws.onmessage = (event) => {
        let data;
        try {
            data = JSON.parse(event.data);
        } catch (error) {
            return;
        }
        handleMessage(data);
    };

    ws.onclose = () => setTimeout(connectWebSocket, 5000);
}

function handleMessage(data) {
    switch (data.type) {
        case 'progress':
            updateProgress(data);
            break;
        case 'agent_status':
            updateAgentStatus(data.agent, data.status);
            break;
        case 'trial_limit':
            addLog(data.message, 'error');
            setMsg('createMsg', data.message, 'error');
            show('trialBar', true);
            break;
        case 'complete':
            handleComplete(data);
            break;
        case 'error':
            handleError(data);
            break;
        default:
            break;
    }
}

function updateProgress(data) {
    show('progressSection', true);
    document.getElementById('progressFill').style.width = `${data.progress}%`;
    document.getElementById('progressText').textContent = `${data.progress}%`;
    document.getElementById('stageName').textContent = data.stage;
    document.getElementById('stageMessage').textContent = data.message;
    addLog(data.message, 'info');
}

function updateAgentStatus(agent, status) {
    const card = document.querySelector(`.agent-card[data-agent="${agent}"]`);
    if (!card) return;
    const statusEl = card.querySelector('.agent-status');
    card.classList.remove('active', 'completed');
    if (status === 'active') {
        card.classList.add('active');
        statusEl.textContent = '运行中';
    } else if (status === 'completed') {
        card.classList.add('completed');
        statusEl.textContent = '完成';
    } else {
        statusEl.textContent = '待命';
    }
}

function addLog(message, level = 'info') {
    const container = document.getElementById('logContainer');
    if (!container) return;
    const entry = document.createElement('div');
    entry.className = `log-entry ${level}`;
    const time = new Date().toLocaleTimeString();
    entry.innerHTML = `<span class="log-time">[${time}]</span><span class="log-message"></span>`;
    entry.querySelector('.log-message').textContent = message;
    container.appendChild(entry);
    container.scrollTop = container.scrollHeight;
    if (container.children.length > 100) {
        container.removeChild(container.firstChild);
    }
}

// ===== 状态 =====

async function refreshStatus() {
    try {
        const status = await api('/api/status');
        applyStatus(status);
        return status;
    } catch (error) {
        setMsg('createMsg', error.message, 'error');
        return null;
    }
}

function applyStatus(status) {
    lastStatus = status;
    isRunning = !!status.is_running;

    document.getElementById('appVersion').textContent = status.version || '-';

    const modeBadge = document.getElementById('modeBadge');
    modeBadge.textContent = status.mode === 'mock' ? '离线 mock 模式' : 'DeepSeek 模式';
    modeBadge.classList.toggle('warn', status.mode === 'mock');

    const license = status.license || {};
    const licenseBadge = document.getElementById('licenseBadge');
    licenseBadge.textContent = license.licensed
        ? `已授权 · ${license.edition_name}`
        : '免费试用';
    licenseBadge.classList.toggle('warn', !license.licensed);

    document.getElementById('machineBadge').textContent = `机器码 ${license.machine || '-'}`;
    document.getElementById('licenseMachine').textContent = license.machine || '-';
    document.getElementById('licenseEdition').textContent = license.licensed
        ? `${license.edition_name}（${license.license_id}）`
        : '免费试用（3 章 / 1 万字）';

    show('trialBar', !license.licensed);
    if (!license.licensed) {
        const trial = status.trial || {};
        const remaining = Number.isFinite(trial.remaining_chapters)
            ? trial.remaining_chapters
            : 0;
        document.getElementById('trialText').textContent = trial.valid
            ? `整机剩余免费试用 ${remaining} 章（上限 ${trial.max_chapters || 3} 章 / ${trial.max_words || 10000} 字，与项目无关）`
            : (trial.message || '试用账本不可用，已按剩余 0 章处理；已授权用户不受影响');
    }

    // 配置向导：未配置时主体显示
    const configured = !!status.configured;
    show('wizardSection', true);
    if (configured) {
        document.getElementById('wizardMsg').textContent = '已配置完成，可修改后重新保存';
    }

    const config = status.config || {};
    if (!document.getElementById('baseUrl').value) {
        document.getElementById('baseUrl').value = config.base_url || 'https://api.deepseek.com/v1';
    }
    if (!document.getElementById('modelName').value) {
        document.getElementById('modelName').value = config.pro_model || 'deepseek-chat';
    }
    if (!document.getElementById('outputDirInput').value) {
        document.getElementById('outputDirInput').value = config.output_dir || './output';
    }

    const project = status.project || {};
    if (project.chapters_done && !document.getElementById('chapterNumber').dataset.touched) {
        document.getElementById('chapterNumber').value = Math.max(1, project.chapters_done);
    }

    if (isRunning) {
        show('progressSection', true);
        show('resultSection', false);
        document.getElementById('progressFill').style.width = `${status.progress || 0}%`;
        document.getElementById('progressText').textContent = `${status.progress || 0}%`;
        document.getElementById('stageName').textContent = status.stage || '运行中';
        document.getElementById('startBtn').disabled = true;
        document.getElementById('resumeBtn').disabled = true;
    } else {
        document.getElementById('startBtn').disabled = false;
        document.getElementById('resumeBtn').disabled = false;
    }
}

function startPolling() {
    if (statusTimer) return;
    statusTimer = setInterval(async () => {
        const status = await refreshStatus();
        if (status && !status.is_running) {
            await loadProjects();
        }
    }, 2000);
}

// ===== F1 配置向导 =====

async function saveConfig() {
    const button = document.getElementById('saveConfigBtn');
    button.disabled = true;
    setMsg('wizardMsg', '正在保存并测试连通...', 'info');

    const payload = {
        api_key: document.getElementById('apiKey').value.trim() || null,
        base_url: document.getElementById('baseUrl').value.trim() || null,
        pro_model: document.getElementById('modelName').value.trim() || null,
        flash_model: document.getElementById('modelName').value.trim() || null,
        output_dir: document.getElementById('outputDirInput').value.trim() || null,
        mock: document.getElementById('mockMode').checked,
    };

    try {
        const result = await api('/api/config', {
            method: 'POST',
            body: JSON.stringify(payload),
        });
        document.getElementById('apiKey').value = '';
        setMsg('wizardMsg', `保存成功（${result.mode === 'mock' ? '离线模式' : 'DeepSeek 模式'}）`, 'success');
        await refreshStatus();
    } catch (error) {
        if (error.status === 401) {
            setMsg('wizardMsg', `API Key 校验失败：${error.message}`, 'error');
        } else {
            setMsg('wizardMsg', error.message, 'error');
        }
    } finally {
        button.disabled = false;
    }
}

// ===== F3 授权 =====

async function activateLicense() {
    const token = document.getElementById('licenseInput').value.trim();
    if (!token) {
        setMsg('licenseMsg', '请先粘贴授权码', 'error');
        return;
    }
    try {
        const result = await api('/api/license', {
            method: 'POST',
            body: JSON.stringify({ license: token }),
        });
        setMsg('licenseMsg', `激活成功：${result.license.edition_name}`, 'success');
        document.getElementById('licenseInput').value = '';
        await refreshStatus();
    } catch (error) {
        const extra = error.data && error.data.machine ? `（本机机器码 ${error.data.machine}）` : '';
        setMsg('licenseMsg', `${error.message}${extra}`, 'error');
    }
}

async function deactivateLicense() {
    try {
        await api('/api/license', { method: 'DELETE' });
        setMsg('licenseMsg', '已退出授权，回到免费试用', 'info');
        await refreshStatus();
    } catch (error) {
        setMsg('licenseMsg', error.message, 'error');
    }
}

// ===== 创作 / 续跑 =====

function maxChaptersValue() {
    const value = parseInt(document.getElementById('maxChapters').value, 10);
    return Number.isFinite(value) && value > 0 ? value : null;
}

async function startCreation() {
    const keywords = document.getElementById('keywords').value.trim();
    if (!keywords) {
        setMsg('createMsg', '请输入关键词', 'error');
        return;
    }
    setMsg('createMsg', '正在启动…', 'info');
    try {
        const result = await api('/api/create', {
            method: 'POST',
            body: JSON.stringify({
                keywords: keywords.split(/\s+/),
                genre: document.getElementById('genre').value,
                target_words: parseInt(document.getElementById('targetWords').value, 10),
                max_chapters: maxChaptersValue(),
            }),
        });
        setMsg('createMsg', `任务已启动：${result.project_id}`, 'success');
        document.getElementById('logContainer').innerHTML = '';
        show('progressSection', true);
        show('resultSection', false);
        await refreshStatus();
        await loadProjects();
    } catch (error) {
        if (error.status === 402 || error.code === 'TRIAL_LIMIT') {
            setMsg('createMsg', `${error.message}（已用满试用额度，请输入授权码解锁）`, 'error');
            show('trialBar', true);
        } else {
            setMsg('createMsg', error.message, 'error');
        }
    }
}

async function resumeCreation(projectId) {
    setMsg('createMsg', '正在从断点继续…', 'info');
    try {
        const result = await api('/api/resume', {
            method: 'POST',
            body: JSON.stringify({ project_id: projectId || null, max_chapters: maxChaptersValue() }),
        });
        setMsg('createMsg', `已继续项目 ${result.project_id}`, 'success');
        show('progressSection', true);
        show('resultSection', false);
        await refreshStatus();
    } catch (error) {
        if (error.status === 402 || error.code === 'TRIAL_LIMIT') {
            setMsg('createMsg', `${error.message}（请先激活授权）`, 'error');
        } else {
            setMsg('createMsg', error.message, 'error');
        }
    }
}

// ===== F5 单章改写 =====

async function rewriteChapter() {
    const chapterNumber = parseInt(document.getElementById('chapterNumber').value, 10);
    const instruction = document.getElementById('rewriteInstruction').value.trim();
    if (!chapterNumber || chapterNumber < 1) {
        setMsg('chapterMsg', '请填写正确的章节号', 'error');
        return;
    }
    const button = document.getElementById('rewriteBtn');
    button.disabled = true;
    setMsg('chapterMsg', '正在改写并做 10 维校验，请稍候…', 'info');
    try {
        const result = await api('/api/chapter/rewrite', {
            method: 'POST',
            body: JSON.stringify({ chapter_number: chapterNumber, instruction }),
        });
        if (result.status === 'success') {
            setMsg('chapterMsg', `改写完成：第${chapterNumber}章 v${result.version}（${result.word_count}字）`, 'success');
            await loadProjects();
        } else {
            setMsg('chapterMsg', `${result.message}（草稿：${result.draft || '-'}）`, 'error');
        }
    } catch (error) {
        setMsg('chapterMsg', error.message, 'error');
    } finally {
        button.disabled = false;
    }
}

// ===== F4 项目列表 =====

async function loadProjects() {
    try {
        const data = await api('/api/projects');
        const list = document.getElementById('projectsList');
        if (!data.projects || data.projects.length === 0) {
            list.innerHTML = '<div class="hint">暂无项目</div>';
            return;
        }
        list.innerHTML = '';
        data.projects.forEach((project) => {
            const row = document.createElement('div');
            row.className = 'project-row';

            const info = document.createElement('div');
            info.className = 'project-info';
            const title = document.createElement('div');
            title.className = 'project-title';
            title.textContent = `${project.title || '未命名'} · ${project.chapters_done || 0}/${project.chapters_total || 0} 章`;
            const meta = document.createElement('div');
            meta.className = 'project-meta';
            meta.textContent = `${project.id} · ${project.words_done || 0} 字 · ${statusText(project.status)}`;
            info.appendChild(title);
            info.appendChild(meta);

            const button = document.createElement('button');
            button.className = 'small';
            button.textContent = '继续创作';
            button.addEventListener('click', () => resumeCreation(project.id));

            row.appendChild(info);
            row.appendChild(button);
            list.appendChild(row);
        });
    } catch (error) {
        document.getElementById('projectsList').innerHTML = `<div class="hint">${error.message}</div>`;
    }
}

function statusText(status) {
    const map = {
        created: '未开始',
        running: '进行中',
        paused: '已暂停（未达计划章数）',
        completed: '已完成',
        completed_with_drafts: '完成（有草稿）',
        trial_limit: '试用额度用尽',
        failed: '失败',
    };
    return map[status] || status || '-';
}

// ===== 完成 / 错误 =====

function handleComplete(data) {
    isRunning = false;
    document.getElementById('startBtn').disabled = false;
    document.getElementById('resumeBtn').disabled = false;

    show('resultSection', true);
    document.getElementById('totalChapters').textContent = data.chapters || 0;
    document.getElementById('totalWords').textContent = (data.words || 0).toLocaleString();
    document.getElementById('successRate').textContent = `${data.success_rate || 0}%`;
    document.getElementById('outputDir').textContent = data.output_dir || '-';
    document.getElementById('failedChapters').textContent =
        (data.failed_chapters && data.failed_chapters.length) ? data.failed_chapters.join('、') : '无';
    addLog(data.message || '本轮完成', 'success');
    loadProjects();
}

function handleError(data) {
    isRunning = false;
    document.getElementById('startBtn').disabled = false;
    document.getElementById('resumeBtn').disabled = false;
    addLog(`错误: ${data.message}`, 'error');
    setMsg('createMsg', `失败：${data.message}`, 'error');
}

// ===== 初始化 =====

document.addEventListener('DOMContentLoaded', async () => {
    connectWebSocket();
    document.getElementById('saveConfigBtn').addEventListener('click', saveConfig);
    document.getElementById('activateBtn').addEventListener('click', activateLicense);
    document.getElementById('deactivateBtn').addEventListener('click', deactivateLicense);
    document.getElementById('startBtn').addEventListener('click', startCreation);
    document.getElementById('resumeBtn').addEventListener('click', () => resumeCreation(null));
    document.getElementById('rewriteBtn').addEventListener('click', rewriteChapter);
    document.getElementById('newTaskBtn').addEventListener('click', () => show('resultSection', false));
    document.getElementById('chapterNumber').addEventListener('input', (event) => {
        event.target.dataset.touched = '1';
    });

    await refreshStatus();
    await loadProjects();
    startPolling();
});
