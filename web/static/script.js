let ws = null;
let isRunning = false;

function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws`;

    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
        addLog('连接成功', 'success');
    };

    ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        handleMessage(data);
    };

    ws.onclose = () => {
        setTimeout(connectWebSocket, 5000);
    };
}

function handleMessage(data) {
    switch (data.type) {
        case 'progress':
            updateProgress(data);
            break;
        case 'log':
            addLog(data.message, data.level);
            break;
        case 'agent_status':
            updateAgentStatus(data.agent, data.status);
            break;
        case 'complete':
            handleComplete(data);
            break;
        case 'error':
            handleError(data);
            break;
    }
}

function updateProgress(data) {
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
    const entry = document.createElement('div');
    entry.className = `log-entry ${level}`;
    const time = new Date().toLocaleTimeString();
    entry.innerHTML = `<span class="log-time">[${time}]</span><span class="log-message">${message}</span>`;
    container.appendChild(entry);
    container.scrollTop = container.scrollHeight;

    if (container.children.length > 100) {
        container.removeChild(container.firstChild);
    }
}

function handleComplete(data) {
    isRunning = false;
    const btn = document.getElementById('startBtn');
    btn.disabled = false;

    document.getElementById('progressSection').style.display = 'none';
    document.getElementById('resultSection').style.display = 'block';

    document.getElementById('totalChapters').textContent = data.chapters || 0;
    document.getElementById('totalWords').textContent = (data.words || 0).toLocaleString();
    document.getElementById('successRate').textContent = `${data.success_rate || 0}%`;
    document.getElementById('outputDir').textContent = data.output_dir || '-';

    addLog('创作完成', 'success');
}

function handleError(data) {
    isRunning = false;
    document.getElementById('startBtn').disabled = false;
    addLog(`错误: ${data.message}`, 'error');
    alert(`创作失败: ${data.message}`);
}

async function startCreation() {
    if (isRunning) return;

    const keywords = document.getElementById('keywords').value.trim();
    const genre = document.getElementById('genre').value;
    const targetWords = parseInt(document.getElementById('targetWords').value);

    if (!keywords) {
        alert('请输入关键词');
        return;
    }

    isRunning = true;
    const btn = document.getElementById('startBtn');
    btn.disabled = true;

    document.getElementById('inputSection').style.display = 'none';
    document.getElementById('progressSection').style.display = 'block';
    document.getElementById('resultSection').style.display = 'none';

    document.getElementById('progressFill').style.width = '0%';
    document.getElementById('progressText').textContent = '0%';
    document.getElementById('logContainer').innerHTML = '';

    document.querySelectorAll('.agent-card').forEach(card => {
        card.classList.remove('active', 'completed');
        card.querySelector('.agent-status').textContent = '待命';
    });

    try {
        const response = await fetch('/api/create', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                keywords: keywords.split(/\s+/),
                genre: genre,
                target_words: targetWords
            })
        });

        const result = await response.json();
        if (result.status !== 'success') {
            throw new Error(result.message);
        }

        addLog('任务已启动', 'success');
    } catch (error) {
        handleError({ message: error.message });
    }
}

function newTask() {
    document.getElementById('inputSection').style.display = 'block';
    document.getElementById('progressSection').style.display = 'none';
    document.getElementById('resultSection').style.display = 'none';
}

async function checkStatus() {
    try {
        const response = await fetch('/api/status');
        const status = await response.json();

        if (status.is_running) {
            isRunning = true;
            document.getElementById('inputSection').style.display = 'none';
            document.getElementById('progressSection').style.display = 'block';
            document.getElementById('startBtn').disabled = true;
        }
    } catch (error) {}
}

document.addEventListener('DOMContentLoaded', () => {
    connectWebSocket();
    document.getElementById('startBtn').addEventListener('click', startCreation);
    document.getElementById('newTaskBtn').addEventListener('click', newTask);
    checkStatus();
});
