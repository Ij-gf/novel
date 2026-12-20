# 稿匠 · AI 小说创作工作台（本地授权版）

基于原 `novel`（8 Agent 全自动 AI 小说系统）改造的**本地运行、用户自带 Key（BYOK）、离线授权、数据不出本机**的网文创作工具。

定位是「人机协作的网文稿件工厂」：作者定方向、定人设、定关键情节点；工具负责世界观/大纲/初稿、多候选择优、10 维一致性审查、断点续跑与合规导出。**不提供自动上传平台、不承诺「一键量产」**。

> 合规提示：导出的每章首行都带 AI 生成显式标识，并生成 `metadata.json`（AIGC 隐式标识字段）。发布前请自行核对目标平台最新的 AI 内容规则与标识要求。

---

## 快速开始

### Windows（推荐）

双击 `start.bat`：首次运行会创建 `.venv`、用清华镜像安装依赖，然后自动打开 `http://127.0.0.1:8000`。

### Linux / macOS

```bash
./start.sh
```

### 手动启动

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt          # chromadb 可选，见 requirements-optional.txt
.venv/bin/python scripts/launch.py                 # 等价于 python web/app.py
```

首次启动没有 `config.yaml` 时会进入**配置向导**：

1. 填写 DeepSeek API Key（只写入本机 `config.yaml`，权限 600，不入库、不上传）；
2. 或勾选「离线模式」先用确定性模拟文本体验完整流程；
3. 保存时会对 Key 做格式校验；真实模式下还会调用 DeepSeek 接口做连通性校验，错误 Key 返回 401 与中文提示。

配置模板见 [`config.example.yaml`](config.example.yaml)，也支持 `${DEEPSEEK_API_KEY}` 环境变量写法。

> 没有 Key 也能启动：`GAOJIANG_MOCK=1` 或配置 `mock.enabled: true` 时使用离线 mock LLM，不产生任何 token 费用。

---

## 功能与验收（F1–F10）

| 编号 | 功能 | 实现位置 | 验收 |
|---|---|---|---|
| F1 | 配置向导 | `core/settings.py`、`web/app.py` (`/api/config`)、`web/static/*` | `scripts/acceptance/f1_config_wizard.py` |
| F2 | 免费 3 章 / 1 万字闸门 | `core/license.py` (`allows`)、`/api/chapter/generate` | `f2_trial_gate.py` |
| F3 | 离线授权（Ed25519 + 机器绑定） | `core/license.py`、`license/keygen.py`、`license/issue.py` | `f3_license.py` |
| F4 | 断点续跑 | `core/project.py`、`/api/projects`、`/api/resume` | `f4_resume.py` |
| F5 | 单章改写 | `agents/generation_agent.py` (`rewrite_chapter`)、`/api/chapter/rewrite` | `f5_rewrite.py` |
| F6 | 失败章留稿 | `web/app.py` (`_produce_chapter`)、`agents/output_agent.py` (`write_draft`) | `f6_draft.py` |
| F7 | 合规导出（显式 + 隐式标识） | `agents/output_agent.py` | `f7_export.py` |
| F8 | 发码台账 | `core/ledger.py`、`license/issue.py`、`/api/ledger` | `f8_ledger.py` |
| F9 | 一键启动脚本 | `start.bat`、`start.sh`、`scripts/launch.py` | `f9_startup.py` |
| F10 | 回归与冒烟 | `tests/`、`scripts/run_acceptance.py` | 见下 |

### 自测命令

```bash
# 单元 / 集成测试（26 条，全部离线、无需 Key）
.venv/bin/python -m pytest -q

# 语法检查
.venv/bin/python -m compileall -q agents core storage utils web main.py license scripts

# 9 条端到端验收（会启动真实 uvicorn 子进程，mock 模式）
.venv/bin/python scripts/run_acceptance.py
```

---

## 离线授权（发码人使用）

客户端只内置验签公钥，私钥仅保存在发码人本机 `keys/`（已 gitignore，绝不分发、不入库）。

### 首次发布前：生成并备份生产密钥（必做）

```bash
python -m license.keygen
```

- 生成 Ed25519 密钥对：私钥写 `keys/license_private.key`（权限 600），公钥写 `keys/license_public.key`；
- **公钥自动写入** 运行目录 `config.yaml` 与仓库 `config.example.yaml` 的 `license.public_key`（保留模板注释）；
- 已存在密钥时默认复用，不会覆盖；确需轮换用 `python -m license.keygen --force`（会先备份旧私钥为 `*.bak`）；
- 可指定路径：`--home <运行目录> --example <模板路径>`，或 `--no-example` 只更新运行配置。

**机主必须做（发布前逐条确认）**

1. **立即备份私钥** `keys/license_private.key` 到本机安全位置（离线盘 / 密码管理器），并记录备份日期；
2. 私钥**绝不**提交 Git、**绝不**打进交付压缩包、**绝不**发给买家；`.gitignore` 已忽略 `keys/`、`*.key`；
3. 私钥丢失 → 无法再用同一把公钥为买家补发授权；私钥泄露 → 授权体系等于失效（需轮换并重新发码）；
4. 发布前确认 `config.yaml` 的 `license.public_key` 非空（可 `python -m license.keygen` 打印核对）；
5. 交付物自检：压缩包内不含 `keys/`、不含 `config.yaml`。

> 当前工作区**没有生成生产密钥**：私钥必须由机主本机生成并保管。`config.example.yaml` 中的 `license.public_key` 保持空值，运行 keygen 后会自动填入。

### 给买家发码

```bash
# 1. 给买家机器码发码（同时写入 data/licenses/orders.csv 台账）
python -m license.issue --machine A1B2-C3D4-E5F6-7890 --buyer 张三 --amount 149

# 2. 校验授权码
python -m license.issue --verify <授权码>

# 3. 查看台账
python -m license.issue --list
```

- 授权串格式：`GJ1.<payload>.<signature>`，payload 内含机器码、版本、有效期；
- 篡改任意字节 → 校验失败；换机 → `MACHINE_MISMATCH`；同一机器码重复发码幂等（不重复写台账）；
- 买家把授权串粘贴到页面「授权」区域即可解锁，全程无网络请求。

---

## 目录与数据

```
<运行目录>/
├── config.yaml            # 本机配置（含 Key，权限 600，已 gitignore）
├── keys/                  # 发码端 Ed25519 密钥（仅发码人本机）
├── data/
│   ├── projects/<项目>/   # 每个项目的 SQLite（大纲/章节/记忆）与向量库
│   ├── license.key        # 本机已激活的授权串
│   └── licenses/orders.csv# 发码台账
├── output/<项目>/         # 导出目录（同一项目覆盖更新，便于续跑/改写重导出）
│   ├── 章节/*.txt         # 每章首行为 AI 生成显式标识
│   ├── drafts/chapter_XXX.draft.txt  # 校验失败章节的留稿
│   ├── metadata.json      # 隐式标识（AIGC 字段）
│   ├── 目录.txt / 书籍信息.txt / 发布检查报告.txt / 番茄上传指南.txt
└── logs/gaojjiang.log
```

运行目录默认是仓库根；设置 `GAOJIANG_HOME` 可指向任意目录（便携版、测试隔离都用它）。

---

## HTTP 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 工作台页面（含配置向导） |
| GET/POST | `/api/config` | 配置状态 / 保存并测试连通 |
| GET/POST/DELETE | `/api/license` | 授权状态 / 激活 / 退出 |
| GET | `/api/status` | 运行状态、试用/授权、当前项目进度 |
| GET | `/api/projects` | 项目列表（含 `已完成/总章数`） |
| GET | `/api/projects/{id}` | 项目详情（章节版本、失败章） |
| POST | `/api/create` | 开始创作（可传 `max_chapters` 限制本次章数） |
| POST | `/api/resume` | 从断点续跑 |
| POST | `/api/chapter/generate` | 按章生成（试用闸门的 HTTP 判定点，超额返回 402） |
| POST | `/api/chapter/rewrite` | 单章按指令改写（版本 +1） |
| POST | `/api/export` | 重新导出（含合规标识） |
| GET | `/api/ledger` | 发码台账（不回显完整授权串） |
| GET | `/api/diagnostics` | 自助诊断（最近日志，不含 Key） |
| WS | `/ws` | 进度与日志推送 |

错误码约定：`TRIAL_LIMIT`（402）、`INVALID_API_KEY`（401）、`MACHINE_MISMATCH`（400）、`BUSY`（409）、`NOT_FOUND`（404）。

---

## 质量门槛（未改动）

- 每章生成 3 个候选，LLM 打分择优；
- 每章 10 维 LLM 校验（字数/时间线/角色状态/伏笔/设定/文风/重复/爽点/钩子/节奏/情感），**2000–3000 字硬性要求保留**；
- 校验不通过的章节不进入正式稿件，但会写入 `drafts/` 留稿并继续后续章节（日志 `skip-and-continue`）；
- 单章改写走同一套校验，通过后才 `version + 1`。

## 技术栈

FastAPI + WebSocket · 原生 HTML/CSS/JS · SQLite · ChromaDB（可选，缺失自动降级）· DeepSeek（BYOK）· Ed25519 离线授权（`cryptography`）

## 打包（由机主在 Windows 执行）

1. 在 Windows 项目目录创建虚拟环境并按 `requirements.txt` 安装依赖（`start.bat` 已内置清华镜像逻辑）；
2. 跑 `.venv\Scripts\python -m pytest -q` 与 `compileall`，退出码必须为 0；
3. 用 PyInstaller 打包 `scripts/launch.py`（产物双击行为应与 `start.bat` 一致）；
4. 冒烟：双击 exe，确认浏览器自动打开且 `/api/status` 返回 `ok`；
5. 交付前确认 exe 内不含任何真实 Key，`keys/license_private.key` 不随包分发。

## License

MIT
