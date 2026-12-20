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
.venv/bin/pip install -r requirements.txt          # 已锁版本；chromadb 可选，见 requirements-optional.txt
.venv/bin/python scripts/launch.py                 # 等价于 python web/app.py
```

首次启动没有 `config.yaml` 时会进入**配置向导**：

1. 填写 DeepSeek API Key（只写入本机 `config.yaml`，权限 600，不入库、不上传）；
2. 或勾选「离线模式」先用确定性模拟文本体验完整流程；
3. 保存时会对 Key 做格式校验；真实模式下还会调用 DeepSeek 接口做连通性校验，错误 Key 返回 401 与中文提示。

配置模板见 [`config.example.yaml`](config.example.yaml)，也支持 `${DEEPSEEK_API_KEY}` 环境变量写法。

### 可选：chromadb 向量记忆

```bash
.venv/bin/pip install -r requirements-optional.txt
```

`chromadb==1.5.9` 与 `tokenizers` 1.x 不兼容：默认嵌入会报
`AttributeError: 'tokenizers.Tokenizer' object has no attribute 'enable_truncation'`，
因此必须同时锁 **`tokenizers==0.23.3`**（不要把 chromadb 留成不锁版本）。未安装 chromadb 时自动降级为本地关键词检索，主流程不受影响。

> 依赖安装：`start.sh` / `start.bat` 默认先用官方源，失败会自动切换清华镜像重试；由于 `requirements.txt` 已锁定精确版本，个别版本在部分镜像可能尚未同步，遇到 404 时请稍后重试或临时改用官方源。

> 没有 Key 也能启动：`GAOJIANG_MOCK=1` 或配置 `mock.enabled: true` 时使用离线 mock LLM，不产生任何 token 费用。

---

## 免费试用：整机额度（B-1 / B1-R）

- 试用计数是**整机账本**，与项目无关，新建项目不会重置；
- 账本路径（统一拼写为 `.gaojiang`）：
  - Windows：`%LOCALAPPDATA%\Gaojiang\trial.json`
  - Linux/macOS：`~/.gaojiang/trial.json`
  - 旧拼写 `~/.gaojang` 存在时，首次启动会自动读取并迁移到新目录，随后删除旧目录；
- 账本**带 HMAC（密钥由机器码 + 内置盐派生）并绑定机器码**：手改 `chapters_used` 归零、伪造/删除 `hmac`、把账本复制到另一台机器，都会校验失败并按剩余 0 章处理；
- 免费额度：**3 章 / 1 万字**（`trial.max_chapters` / `trial.max_words`）；
- `start_novel`、`resume`、`generate_single_chapter`、`run_pipeline` 四个入口统一走同一闸门；
- **账本缺失、损坏或 HMAC 不匹配一律按剩余 0 章处理（fail closed）**，不会自动重建/重置；
- 已授权用户不受限，但用量仍累计（避免退授权后重新白嫖）；
- `/api/status.trial` 与界面提示「整机剩余免费试用 N 章」。

**测试专用开关**：`GAOJIANG_TRIAL_DIR` 与 `GAOJIANG_MACHINE_ID` 仅在**非发行版**且 `GAOJIANG_TEST_MODE=1` 时生效；发行版会彻底忽略这些环境变量，只使用本机真实指纹（N1）。

**账本不可用降级（N7）**：当用户目录只读、或 `~/.gaojiang` 被普通文件占位时，服务不会启动失败；日志记录 `LEDGER_UNAVAILABLE`，试用按剩余 0 章处理，`/api/status.trial.reason/message` 与界面给出可读提示，已授权用户不受影响，已生成数据不受损。

**已知边界（N2/N3）**：
1. 源码发行版中 HMAC 盐可见，具备源码能力的人理论上可重算账本；正式发版以二进制产物缓解；
2. 删除整个账本目录（含 `.trial_seen` 标记）后重启会重新初始化。纯离线架构没有服务端锚点，这一点无法彻底阻止，属已知残余风险。

---

## 本机安全（S-2）

- 服务**只绑定 `127.0.0.1`**，`--host` 传入非回环地址会被忽略并告警；
- CORS 只允许 `http://127.0.0.1:<实际端口>` 与 `http://localhost:<实际端口>`，其他来源一律 403；
- 所有写操作（POST/PUT/PATCH/DELETE）必须携带请求头 `X-Gaojiang-Client`，并校验 Origin/Host 为本机，否则 403；
- 只读接口（GET）不要求该头；WebSocket 同样校验本机 Origin；
- 前端 `script.js` 已自动为写请求附带该头。

错误码：`FORBIDDEN_HOST` / `FORBIDDEN_ORIGIN` / `MISSING_CLIENT_HEADER`（均 403）。

---

## 功能与验收（F1–F12）

| 编号 | 功能 | 实现位置 | 验收 |
|---|---|---|---|
| F1 | 配置向导 | `core/settings.py`、`web/app.py` (`/api/config`)、`web/static/*` | `scripts/acceptance/f1_config_wizard.py` |
| F2 | 免费 3 章 / 1 万字闸门 | `core/trial.py`、`web/app.py` 统一闸门 | `f2_trial_gate.py` |
| F3 | 离线授权（Ed25519 + 机器绑定） | `core/license.py`、`license/keygen.py`、`license/issue.py` | `f3_license.py` |
| F4 | 断点续跑 | `core/project.py`、`/api/projects`、`/api/resume` | `f4_resume.py` |
| F5 | 单章改写 | `agents/generation_agent.py`、`/api/chapter/rewrite` | `f5_rewrite.py` |
| F6 | 失败章留稿 | `web/app.py`、`agents/output_agent.py` (`write_draft`) | `f6_draft.py` |
| F7 | 合规导出（显式 + 隐式标识） | `agents/output_agent.py` | `f7_export.py` |
| F8 | 发码台账 | `core/ledger.py`、`license/issue.py`、`/api/ledger` | `f8_ledger.py` |
| F9 | 一键启动脚本 | `start.bat`、`start.sh`、`scripts/launch.py` | `f9_startup.py` |
| F10 | 回归与冒烟 | `tests/`、`scripts/run_acceptance.py` | 见下 |
| B-1 | 整机试用账本（HMAC + 机器绑定） | `core/trial.py` | `f10_trial_ledger.py`、`f14_trial_hmac.py` |
| S-1 | 发行包/发码端物理分离（公钥冻结） | `license/devtools.py`、`core/build_info.py`、`scripts/build_release.py` | `f11_distribution.py`、`f13_distribution_public_key.py` |
| S-2 | 本机绑定 + 写操作头校验 | `web/app.py` (`LocalOnlyMiddleware`) | `f12_security.py` |
| N1 | 发行版机器码环境变量冻结 | `core/license.py` | `f15_machine_binding.py` |
| F16 | 干净环境安装闸门 | `scripts/check_clean_install.py` | `f16_clean_install.py` |

### 自测命令

```bash
# 单元 / 集成测试（51 条，全部离线、无需 Key）
.venv/bin/python -m pytest -q

# 语法检查
.venv/bin/python -m compileall -q agents core storage utils web main.py license scripts tests

# 16 条端到端验收（含干净环境安装；会启动真实 uvicorn 子进程，mock 模式）
.venv/bin/python scripts/run_acceptance.py
```

### 依赖可安装性闸门

```bash
# 1) 逐个 pin 的可下载性核验（官方 PyPI 优先，失败切清华并记录）
python scripts/verify_pins.py
# 证据写入 docs/pins-verification.json

# 2) 干净环境安装闸门：全新 venv + 官方 PyPI 安装 + pytest + 最小启动
python scripts/check_clean_install.py
# 6 步全过才退出 0；失败分别为 1/2/3，便于定位
```

---

## 离线授权（发码人使用）

客户端只内置验签公钥；**签发/生成密钥的能力放在 `license/devtools.py`**，只存在于开发/发码包，发行包会物理剔除，因此买家无法自签。

- 开发版：验签公钥来自 `config.yaml` 或 `keys/license_public.key`（便于本机测试）；
- 发行版：`core/build_info.py` 中 `DISTRIBUTION=True` 且 `FROZEN_PUBLIC_KEY` 为构建期写入的常量，**验签只认该常量，完全忽略可写的 `config.yaml`**；
- 私钥仅保存在发码人本机 `keys/`（已 gitignore，绝不分发、不入库）。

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
5. 交付物自检：压缩包内不含 `keys/`、不含 `config.yaml`、不含 `data/ output/ logs/`。

> 当前工作区**没有生成生产密钥**：私钥必须由机主本机生成并保管。`config.example.yaml` 中的 `license.public_key` 保持空值，运行 keygen 后会自动填入。

### 给买家发码（发码 SOP）

```bash
# 参数：--machine 机器码 / --plan 套餐 / --order 订单号 / --out 授权码落盘
python -m license.issue --machine A1B2-C3D4-E5F6-7890 --plan standard \
    --order ORD-20261220-001 --out ./license.txt --buyer 张三 --amount 149

# 校验（必须同时提供 --machine，否则明确报错退出 2）
python -m license.issue --verify <授权码> --machine A1B2-C3D4-E5F6-7890

# 查看台账
python -m license.issue --list
```

- 授权串格式：`GJ1.<payload>.<signature>`，payload 内含机器码、套餐（plan）、订单号（order）、版本、有效期；
- `plan` / `order` 同时写入授权载荷与 `data/licenses/orders.csv`（列：order、plan、buyer、machine_code、license_token、edition、amount、issued_at）；
- 篡改任意字节 → 校验失败；换机 → `MACHINE_MISMATCH`；同一机器码重复发码幂等（不重复写台账，若套餐不同会提示人工升级）；
- 买家把授权串粘贴到页面「授权」区域即可解锁，全程无网络请求。

---

## 构建与分发（S-1 / PKG-1）

机主完整发版步骤见 [`docs/03-机主发版清单.md`](docs/03-机主发版清单.md)。

```bash
# 开发/发码包（给机主）：保留 devtools / keygen / issue / build_release / 验收
python scripts/build_release.py --dest /path/gaojiang-mvp-v6.zip

# 用户发行包：物理剔除发码/自签能力，并冻结公钥
python scripts/build_release.py --dest /path/gaojiang-dist.zip \
    --distribution --public-key <64位hex公钥>
```

- 发行包**按路径段**物理剔除（不再依赖集合交集，`scripts/acceptance/` 规则确实生效）：
  - 任意路径段为 `tests`
  - 以 `scripts/acceptance/` 开头的全部文件、`scripts/run_acceptance.py`
  - `license/keygen.py`、`license/issue.py`、`license/devtools.py`、`license/__main__.py`、`scripts/build_release.py`
- 发行包构建时写入 `core/build_info.py`（`DISTRIBUTION = True` + `FROZEN_PUBLIC_KEY`），并向 `config.example.yaml` / 内建 `core/config.py` 写入同一公钥；**公钥为空/非法直接失败（退出码 2）**；
- 发行包会用 `docs/README-DIST.md` **覆盖 README.md 为买家版**：只讲填 Key、取机器码、粘贴授权、免费额度、数据目录、FAQ 与售后，不含任何发码命令；
- 压缩包条目使用固定时间戳与权限，同一源码多次构建**字节级一致**（可复现，md5 相同）；
- 构建后自动断言上述路径不存在、买家版 README 合规、`build_info` 注入成功、无私钥/`config.yaml`/`data/output/logs`，并输出文件数；
- 发行包无法自签（无 keygen/issue/devtools），但能用冻结公钥验签由机主私钥签发的授权；改 `config.yaml` 公钥不影响验签结果。

---

## 目录与数据

```
<运行目录>/
├── config.yaml            # 本机配置（含 Key，权限 600，已 gitignore）
├── keys/                  # 发码端 Ed25519 密钥（仅发码人本机，绝不随包）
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

试用账本在操作系统用户数据目录（见上文「免费试用」），不在项目目录内。

运行目录默认是仓库根；设置 `GAOJIANG_HOME` 可指向任意目录（便携版、测试隔离都用它）。

---

## HTTP 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 工作台页面（含配置向导） |
| GET/POST | `/api/config` | 配置状态 / 保存并测试连通 |
| GET/POST/DELETE | `/api/license` | 授权状态（含机器码、plan、order、验签公钥来源）/ 激活 / 退出 |
| GET | `/api/status` | 运行状态、试用/授权、当前项目进度 |
| GET | `/api/projects` | 项目列表（含 `已完成/总章数`） |
| GET | `/api/projects/{id}` | 项目详情（章节版本、失败章） |
| POST | `/api/create` | 开始创作（可传 `max_chapters` 限制本次章数） |
| POST | `/api/resume` | 从断点续跑 |
| POST | `/api/chapter/generate` | 按章生成（试用闸门 HTTP 判定点，超额 402） |
| POST | `/api/chapter/rewrite` | 单章按指令改写（版本 +1） |
| POST | `/api/export` | 重新导出（含合规标识） |
| GET | `/api/ledger` | 发码台账（不回显完整授权串） |
| GET | `/api/diagnostics` | 自助诊断（最近日志，不含 Key） |
| WS | `/ws` | 进度与日志推送 |

错误码约定：`TRIAL_LIMIT`（402）、`INVALID_API_KEY`（401）、`MACHINE_MISMATCH`（400）、`BUSY`（409）、`NOT_FOUND`（404）、`FORBIDDEN_*`/`MISSING_CLIENT_HEADER`（403）。

项目状态：`created` 未开始、`running` 进行中、`paused` 已暂停（未达计划章数）、`trial_limit` 试用额度用尽、`completed` 计划章节全部完成、`completed_with_drafts` 完成但有失败草稿、`failed` 失败。

---

## 质量门槛（未改动）

- 每章生成 3 个候选，LLM 打分择优；
- 每章 10 维 LLM 校验（字数/时间线/角色状态/伏笔/设定/文风/重复/爽点/钩子/节奏/情感），**2000–3000 字硬性要求保留**；
- 校验不通过的章节不进入正式稿件，但会写入 `drafts/` 留稿并继续后续章节（日志 `skip-and-continue`）；
- 单章改写走同一套校验，通过后才 `version + 1`。

## 技术栈

FastAPI + WebSocket · 原生 HTML/CSS/JS · SQLite · ChromaDB（可选，缺失自动降级）· DeepSeek（BYOK）· Ed25519 离线授权（`cryptography`）

## 打包（由机主在 Windows 执行）

1. 在 Windows 项目目录创建虚拟环境并按 `requirements.txt` 安装依赖（已锁版本；`start.bat` 内置清华镜像逻辑）；
2. 跑 `.venv\Scripts\python -m pytest -q` 与 `compileall`，退出码必须为 0；
3. 用 PyInstaller 打包 `scripts/launch.py`（产物双击行为应与 `start.bat` 一致）；
4. 冒烟：双击 exe，确认浏览器自动打开且 `/api/status` 返回 `ok`；
5. 交付前确认 exe 内不含任何真实 Key，`keys/license_private.key` 不随包分发。

## License

MIT
