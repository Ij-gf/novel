# AI Novel Creator - AI小说创作系统

全自动AI小说创作系统，多Agent协同，专为番茄小说平台优化。只需输入关键词，系统自动完成世界观构建、角色设计、大纲规划、章节生成、质量校验，最终交付完整小说。

## 特性

- **多Agent协同架构**：8个专业Agent各司其职，协同工作
- **10维质量校验**：每章生成后自动进行10个维度AI审核
- **分层记忆系统**：场景→章节→卷→全书四级记忆管理
- **去AI化写作**：内置反AI味策略，输出更像真人写的网文
- **番茄平台适配**：章节长度、爽点密度、钩子设计、敏感词过滤
- **全局一致性校验**：全书完成后自动回顾检查前后矛盾
- **Web界面**：科技感极简风格，实时进度展示
- **支持DeepSeek V4 Pro/Flash模型**

## 系统架构

```
用户输入关键词
    ↓
总控Agent (Coordinator)
    ↓
世界观Agent → 角色Agent → 规划Agent
    ↓
生成Agent (3候选) → LLM评分选最佳
    ↓
校验Agent (10维检查)
    ↓
记忆Agent (更新上下文)
    ↓
循环直到所有章节完成
    ↓
全局一致性校验
    ↓
输出Agent (格式化+敏感词过滤+导出)
```

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置API Key

复制配置模板并填入你的DeepSeek API Key：

```bash
cp config.example.yaml config.yaml
```

编辑 `config.yaml`，填入你的API Key。

### 3. 启动

**Web界面方式：**

```bash
python web/app.py
```

然后浏览器打开 http://localhost:8000

**命令行方式：**

```bash
python main.py --keywords 都市 重生 商战 --genre 都市 --words 300000
```

## 配置说明

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `deepseek.api_key` | DeepSeek API Key | 必填 |
| `novel.keywords` | 默认关键词 | ["都市", "重生", "商战"] |
| `novel.genre` | 小说类型 | "都市" |
| `novel.target_words` | 目标字数 | 300000 |
| `novel.chapter_length` | 每章字数 | 2500 |
| `generation.n_candidates` | 候选生成数量 | 3 |
| `generation.max_retries` | 最大重试次数 | 3 |
| `verification.threshold` | 校验通过阈值 | 0.8 |

## 输出格式

小说生成完成后，会在 `output/` 目录生成：

```
output/novel_书名_时间戳/
├── 书籍信息.txt          # 书名、分类、简介、标签
├── 目录.txt              # 全书目录
├── 章节/                 # 所有章节文件
│   ├── 第001章_xxx.txt
│   ├── 第002章_xxx.txt
│   └── ...
├── 发布检查报告.txt       # 质量校验报告
└── 番茄上传指南.txt       # 上传步骤说明
```

## 质量保障

1. **3候选择优** - LLM从爽点、钩子、文笔、节奏4维度评分选最佳
2. **10维AI校验** - 时间线、角色状态、伏笔、设定、文风、重复、爽点、钩子、节奏、情感
3. **分层记忆** - 最近3章摘要+角色状态+待回收伏笔+向量检索
4. **校验失败分级处理** - 严重问题重规划，轻微问题重生成
5. **全局一致性校验** - 全书完成后抽样前后章节回顾检查

## 技术栈

- **后端**：FastAPI + WebSocket
- **前端**：原生HTML/CSS/JS
- **LLM**：DeepSeek V4 Pro/Flash
- **向量数据库**：ChromaDB
- **KV存储**：SQLite

## License

MIT
