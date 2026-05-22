# MuseGent MVP 开发计划

> AI 辅助开发路线图，7天打通闭环

---

## 当前状态（2026-04-12）

- Phase 0 已完成，并补做了工程对齐：
  - `musegent` / `python -m musegent` 入口统一到包内 CLI。
  - `storage/init.py` 已改为复用 `database.init_db()`，数据库 schema 只有一份来源。
  - `.env.example` 中的 `ANTHROPIC_API_KEY`、`MUSEGENT_DB_PATH` 等变量已与 `config.py` 显式对齐。
- Phase 1 已完成核心能力，并补上命令行闭环：
  - `RecordStore`、去重、查询、统计稳定可用。
  - 已支持 `musegent add`、`musegent list`、`musegent list --today`、`musegent stats`、`musegent connect`、`musegent config`、`musegent healthcheck`。
  - 已补集成测试，覆盖配置别名、数据库初始化脚本和 CLI 命令链路。
- Phase 2 已完成：
  - LLM 层按多 Provider 架构实现，不锁定单一模型厂商。
  - 已实现 Anthropic / OpenAI / Qwen / MiniMax / GLM / Local 运行时 adapter、5 个任务 Prompt、重试 / 回退和主备模型健康检查。
  - 主模型与备用模型配置已完成，主模型异常时自动回退备用模型。
- Phase 3 已完成（commit `6ebf821` + `d91be87` + `e8c20ee` + `d299ca6`）：
  - `core/orchestrator.py` — 5步 pipeline 串联，前两步并发执行。
  - `core/data.py` — `CaptureResult` frozen dataclass，5字段结构化输出。
  - `Record.status` 已改为 `RecordStatus` enum 类型（pending/confirmed/failed）。
  - LLMService 实例复用，CLI 每次请求不再重建服务。
- Phase 4 已完成（commit `d0eec53` + `788c113`）：
  - `musegent recall <query>` 单命令实现完成，支持 `--limit` / `--json` 选项。
  - `musegent add / list / stats / connect / config / healthcheck / repl` 全部稳定可用。
  - Gateway IntentClassifier 实现完成（commit `788c113`），意图分类位于 Gateway 层，判断消息类型为 `capture_record / recall_query / search_existing / unsupported_command`。

---

## 目标

**7天内打通首条可运行闭环**

```
记录捕获 → AI 结构化 → 存储 → 回执确认
```

---

## 阶段规划

### Phase 0：项目初始化
**目标**：搭建开发环境，可运行空壳

| 任务 | 说明 | 产出 |
|------|------|------|
| 0.1 创建项目结构 | 按照 06_DEVELOPMENT_GUIDE.md 创建目录 | 目录骨架 |
| 0.2 配置依赖 | requirements.txt + 安装 | 可 import |
| 0.3 配置环境变量 | .env.example + 加载 | 配置加载模块 |
| 0.4 CLI 入口 | `musegent` 命令可运行 | REPL 界面 |
| 0.5 数据库初始化 | SQLite 创建表 | 可存储数据 |

**验收**：运行 `musegent` 或 `python -m musegent` 显示 REPL 界面，`make db` 使用统一 schema 初始化数据库

**版本管理**：`git add -A && git commit -m "feat: Phase 0 完成"`

---

### Phase 1：数据层
**目标**：存储功能可用

| 任务 | 说明 | 产出 |
|------|------|------|
| 1.1 SQLite 操作封装 | database.py | CRUD 操作 |
| 1.2 RecordStore 实现 | record_store.py | 记录存储 |
| 1.3 去重逻辑 | hash 去重 + 窗口检测 | 无重复 |
| 1.4 基础查询 | list / get | 可查询记录 |

**验收**：
```bash
musegent add "测试记录"
musegent list
musegent stats
# 能看到记录
```

**版本管理**：`git add -A && git commit -m "feat: Phase 1 完成"`

---

### Phase 2：LLM 层
**目标**：AI 调用可用

| 任务 | 说明 | 产出 |
|------|------|------|
| 2.1 LLMClient 抽象 + Provider Registry | llm/client.py + registry.py | 统一接口、统一鉴权入口 |
| 2.2 Provider Adapter 实现 | anthropic / openai / qwen / minimax / glm / local | 多模型接入能力 |
| 2.3 Prompt 模板 | llm/prompts/ | 5 个 Prompt |
| 2.4 模型路由 + 主备模型配置 | router.py + fallback_policy.py | 按任务选模型、定义第二模型 |
| 2.5 重试机制 + 健康检查 | retry_handler.py + healthcheck.py | 主模型异常时自动回退备用模型 |

**验收**：
```python
result = llm.content_understanding("测试文本")
# 返回结构化结果

result = llm.intent_guess("测试文本")
# 主模型异常时自动回退第二模型
```

**版本管理**：`git add -A && git commit -m "feat: Phase 2 完成"`

---

### Phase 3：Core 层
**目标**：AI Pipeline 完整 ✅

| 任务 | 说明 | 产出 | 状态 |
|------|------|------|------|
| 3.1 Content Understanding | 内容理解 Prompt | 提取信息 | ✅ |
| 3.2 Intent Guess | 意图推测 Prompt | why_saved | ✅ |
| 3.3 Context Hypothesis | 语境补全 Prompt | context | ✅ |
| 3.4 Relation Extraction | 关联提取 Prompt | topics | ✅ |
| 3.5 Action Suggestion | 行动建议 Prompt | actions | ✅ |
| 3.6 Orchestrator | 串联 5 步 | 完整 pipeline | ✅ |
| Intent Classifier | 意图分类（capture_record / recall_query / search_existing） | Gateway 路由 | ⏳ 待 Gateway 阶段实现 |

> **说明**：Intent Classifier 在 PROJECT_RULES §4.3 列为 Core 模块职责，但按 §4.1 分层约束，意图分类属于 Gateway 层（消息入口协议归一化之后、业务逻辑分发之前），将在 Phase 5 飞书接入前完成。

**产出文件**：
- `core/data.py` — `CaptureResult` frozen dataclass（summary / why_saved / context / topics / actions / confidence）
- `core/orchestrator.py` — `Orchestrator` 类 + `capture()` 函数，前两步并发执行
- `core/__init__.py` — 导出 `CaptureResult / Orchestrator / capture`
- `llm/service.py` — `capture()` 改为 async，前两步 `asyncio.gather` 并发
- `storage/record_store.py` — `Record.status` 改为 `RecordStatus` enum 类型

**验收**：
```python
result = orchestrator.capture("测试文本", link=None)
# 返回 5 字段完整结构
```

**版本管理**：
- `6ebf821` — feat: Phase 3 完成
- `d91be87` — perf: 并行化前两步 LLM 调用
- `e8c20ee` — refactor: Record.status → RecordStatus enum
- `d299ca6` — perf: LLMService 实例复用

---

### Phase 4：CLI 命令
**目标**：CLI 功能完整 ✅

| 任务 | 说明 | 产出 | 状态 |
|------|------|------|------|
| 4.1 /add 命令 | 添加记录 + 链接支持 | 完整闭环 | ✅ |
| 4.2 /list 命令 | 列表查询 | 历史浏览 | ✅ |
| 4.3 /recall 命令 | 回温查询（基础版） | 搜索功能 | ✅ |
| 4.4 /stats 命令 | 统计信息 | 数据概览 | ✅ |
| 4.5 首次使用模型接入向导 | 类似 Claude Code / OpenCode 的 provider 选择流程 | 用户完成主模型与备用模型接入 | ✅ |
| 4.6 /help 命令 | 帮助信息 | 使用说明 | ✅ |

**额外完成**：
- Gateway IntentClassifier 实现（意图分类：capture_record / recall_query / search_existing）

**验收**：
```bash
musegent add "刚看到一个很棒的 agent skill 设计" -l https://example.com
# 显示完整回执

musegent list --today
# 显示今天记录

musegent recall "agent skill"
# 搜索已有记录
```

**版本管理**：
- `d0eec53` — feat: 实现 musegent recall 单命令
- `788c113` — feat: 实现 Gateway Intent Classifier

---

### Phase 5：飞书接入
**目标**：飞书 Bot 可用 ✅

| 任务 | 说明 | 产出 | 状态 |
|------|------|------|------|
| 5.1 飞书 Adapter | feishu_adapter.py | 消息接收 | ✅ |
| 5.2 Normalizer | 统一消息格式 | InboundMessage | ✅ |
| 5.3 Session 管理 | session.py | 群聊/私聊 | ✅ |
| 5.4 Guardrails | 限流/去重 | 安全保护 | ✅ |
| 5.5 Delivery | 回发飞书 | 消息投递 | ✅ |

**额外完成**：
- WebSocket 长连接模式（无需 ngrok / 公网 URL）
- lark-oapi 事件对象正确解析（EventSender / UserId 属性访问）
- 飞书 Send Message API `receive_id_type` 为 URL query 参数（而非 body 字段）

**验收**：
```bash
# 在飞书发消息给 Bot
Bot 回复完整回执
```

**版本管理**：`git add -A && git commit -m "feat: Phase 5 完成 - 飞书接入 Gateway 模块落地"`

---

### Phase 6：微信接入
**目标**：微信可接入

| 任务 | 说明 | 产出 |
|------|------|------|
| 6.1 微信 Adapter | weixin_adapter.py | 消息接收 |
| 6.2 微信 Delivery | 回发微信 | 消息投递 |
| 6.3 跨平台测试 | 飞书+微信双通道 | 双端可用 |

**验收**：
```bash
# 在微信发消息
Bot 回复完整回执
```

**版本管理**：`git add -A && git commit -m "feat: Phase 6 完成 - MVP 达成"`

---

## 里程碑

| 里程碑 | 状态 | 说明 |
|--------|------|------|
| M1: 空壳可运行 | ✅ | Phase 0 完成 |
| M2: 数据可用 | ✅ | Phase 1 完成 |
| M3: AI 可用 | ✅ | Phase 2 + Phase 3 完成，5 步 pipeline 完整 |
| M4: CLI 完整 | ✅ | Phase 4 完成 |
| M5: 飞书接入 | ✅ | Phase 5 完成，WebSocket 长连接，消息收发正常 |
| M6: 微信接入 | ⏳ | 待 Phase 6，MVP 达成 |

---

## 每日任务分配

### Day 1
- [ ] 项目结构创建
- [ ] requirements.txt
- [ ] CLI REPL 空壳
- [ ] 数据库初始化

### Day 2
- [ ] SQLite CRUD
- [ ] RecordStore
- [ ] 去重逻辑
- [ ] /list 命令

### Day 3
- [x] LLMClient 抽象
- [x] Provider Registry
- [x] Claude / GPT / Qwen / MiniMax / GLM / Local Adapter 骨架
- [x] Content Understanding Prompt

### Day 4
- [x] 主模型 / 备用模型配置
- [x] 模型路由 + 自动回退第二模型
- [x] Intent Guess Prompt
- [x] Context Hypothesis Prompt
- [x] Relation Extraction Prompt
- [x] Action Suggestion Prompt
- [x] Orchestrator

### Day 5
- [x] /add 命令完整实现
- [ ] /recall 命令
- [x] /stats 命令
- [x] 首次使用模型接入向导
- [x] 输出格式化

### Day 6
- [x] 飞书 Adapter
- [x] Normalizer + Session
- [x] Guardrails
- [x] 飞书 Delivery
- [x] 端到端测试

### Day 7
- [ ] 微信 Adapter
- [ ] 微信 Delivery
- [ ] 跨平台测试
- [ ] 文档完善
- [ ] 演示准备

---

## 快速开始

```bash
# 1. 克隆/进入项目
cd musegent

# 2. 安装依赖
make install

# 3. 配置环境变量
cp .env.example .env
# 编辑 .env 填入你选定 provider 的 API Key，或先运行 musegent connect

# 4. 初始化数据库
make db

# 5. 配置主模型 / 备用模型
musegent connect

# 6. 运行 CLI
make dev

# 7. 使用
🎯 MuseGent > /add 刚看到一个很棒的 agent skill 设计
```

---

## 参考文档

| 文档 | 位置 |
|------|------|
| 项目概述 | [01_PROJECT_OVERVIEW.md](../PROJECT_MAP/01_PROJECT_OVERVIEW.md) |
| 系统架构 | [02_ARCHITECTURE.md](../PROJECT_MAP/02_ARCHITECTURE.md) |
| MVP 需求 | [03_MVP_REQUIREMENTS.md](../PROJECT_MAP/03_MVP_REQUIREMENTS.md) |
| Prompt 体系 | [04_PROMPT_SYSTEM.md](../PROJECT_MAP/04_PROMPT_SYSTEM.md) |
| CLI 设计 | [08_CLI_DESIGN.md](../PROJECT_MAP/08_CLI_DESIGN.md) |
| 开发指南 | [06_DEVELOPMENT_GUIDE.md](../PROJECT_MAP/06_DEVELOPMENT_GUIDE.md) |
