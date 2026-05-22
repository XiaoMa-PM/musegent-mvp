# MuseGent

个人认知流管理系统（Cognitive Flow System）。

> MVP 阶段开源项目，仍在快速演进。欢迎试用、提 Issue、贡献代码。

## 项目状态

- **Phase 0–1：基础闭环** — 项目结构、配置加载、数据库、CLI 入口；`RecordStore`、去重、`list/search/stats/update` 已落地并有测试覆盖。
- **Phase 2：多模型接入** — `LLMClient` 抽象、Provider Registry、主/备模型配置；Anthropic / OpenAI / Qwen / MiniMax / GLM / Local 运行时 adapter；重试与回退；`healthcheck`；CLI / REPL 的 5 步 AI 结构化捕获。
- **Phase 5–6：Channel 接入** — 飞书、微信/企业微信 Gateway 模块（adapters / normalizer / session / guardrails / intake / delivery）已落地。
- 当前已可用命令：`musegent`、`musegent repl`、`musegent add "..."`、`musegent list`、`musegent list --today`、`musegent stats`、`musegent connect`、`musegent config`、`musegent healthcheck`。

首次使用通过 `musegent connect` 或 REPL 中的 `/connect` 提供类似 `Claude Code` / `OpenCode` 风格的模型接入向导，由用户主动选择供应商或本地接入方式。备用模型可来自任意厂商或本地部署，在主模型异常时自动回退使用。

## 产品概述

MuseGent 不是一个笔记工具，而是一个**认知流系统**，用于解决信息记录中的三个关键断点：

1. **捕获入口混乱** — 灵感出现时不知道该丢到哪里，最终不记录
2. **语境丢失（Context Missing）** — 只记录"内容"，不记录"为什么重要"，回看时无法理解当时的认知状态
3. **缺乏触发机制（Activation Missing）** — 没有"什么时候该回看"和"为什么该回看"

## 核心价值链路

```
捕获 → 结构化 → 语境补全 → 存储 → 回温 → 再行动
```

## MVP 目标

**7天内打通首条可运行闭环**，仅支持：
- 记录捕获（飞书 Bot / 微信 / CLI）
- AI 结构化处理
- 存储 + 回执确认

**MVP 不包含**：回温系统 / 周整理 / 复杂 UI / 知识图谱

## CLI 产品入口

MuseGent 提供**产品级 CLI**，支持两种交互模式：

### 交互模式（REPL）
```bash
$ musegent

         ╔═══════════════════════════════╗
         ║      M u s e G e n t        ║
         ╚═══════════════════════════════╝

              ┌───────────────────┐
              │   ╭─╮  ◉    ◉   │    你的灵光碎片大脑
              │   ╰─╯    ω     │
              │     ╲  ___  ╱   │
              │      ╰─────╯    │
              └───────────────────┘

    ─────────────────────────────────────────────────
    CLI v1.0.0  ·  /help for commands  ·  API: ●
    ─────────────────────────────────────────────────

🎯 MuseGent > 刚看到一个很棒的 agent skill 设计

✅ 已记录
💡 为什么记：学习新技术方案
🔗 语境：你可能是在研究 Agent 架构
📎 关联：agent skill / task graph
🎯 下一步：研究 task graph 实现
```

### 单命令模式
```bash
musegent add "刚看到一个很棒的 agent skill 设计" -l https://example.com
musegent list --today
musegent stats
musegent connect
musegent config
```

当前单命令模式已经落地 `add / list / stats / connect / config / healthcheck`，`recall` 仍按路线图待实现。

**技术栈**：Textual (TUI) + Rich (输出格式化) + Typer (CLI)

## AI 能力体系（核心护城河）

MuseGent 的真正护城河不是 UI、Channel 或技术架构，而是 **AI 认知重建能力**：

| 能力 | 目标 |
|------|------|
| Content Understanding | 提取"最小必要信息"，不泛总结 |
| Intent Guess | 推测用户"为什么记这条" — **核心能力** |
| Context Hypothesis | 还原用户当时的工作语境 |
| Related Topics | 生成最少但有用的关联 |
| Action Suggestion | 把"认知"转为"可执行行动" |

**三条硬约束**：
- 不允许编造上下文
- 不允许泛总结
- 不允许信息扩写

## 系统架构

```
┌─────────────────────────────────────────────────────┐
│                    Channel 层                        │
│              (飞书 / 微信 / CLI)                      │
├─────────────────────────────────────────────────────┤
│               Messaging Gateway 层                   │
│  adapters / normalizer / session / guardrails /    │
│  intake / delivery                                   │
├─────────────────────────────────────────────────────┤
│                 Musegent Core 层                     │
│  Intent Classifier / Content Understanding /        │
│  Intent Guess / Context Reconstruction /             │
│  Relation Extractor / Action Suggestion /          │
│  Persistence Orchestrator                           │
├─────────────────────────────────────────────────────┤
│                  LLM Client 层                       │
│  Router / Retry Handler / Rate Limiter /           │
│  Error Classifier / Prompt Templates                │
├─────────────────────────────────────────────────────┤
│                    Storage 层                        │
│      (SQLite → Postgres + pgvector)                 │
│   Record Store / Blob Storage / Retrieval Index     │
└─────────────────────────────────────────────────────┘
```

## 核心技术决策

| 维度 | MVP | V2 |
|------|-----|-----|
| 数据库 | SQLite | Postgres + pgvector |
| 检索 | 关键词 | embedding + rerank |
| LLM | 多 Provider 统一抽象 + 首次接入向导 + 主/备模型配置 | 多模型路由 + 自动降级 + 本地模型 |
| 部署 | 单体本地 | 微服务拆分 |

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 准备环境变量
cp .env.example .env
#   按需填入 ANTHROPIC_API_KEY / OPENAI_API_KEY / QWEN_API_KEY ... 之一

# 3. 启动 REPL
musegent

# 或单命令
musegent add "刚看到一个很棒的 agent skill 设计"
musegent list --today
musegent stats

# 首次使用，运行接入向导
musegent connect
```

## 项目文档

### 开发路线图 (ROADMAP)
- [ROADMAP/README.md](./ROADMAP/README.md) — 路线图索引
- [01_MVP开发计划.md](./ROADMAP/01_MVP开发计划.md) — 7天开发计划

### 设计文档 (PROJECT_MAP)
- [01_PROJECT_OVERVIEW.md](./PROJECT_MAP/01_PROJECT_OVERVIEW.md) — 项目概述
- [02_ARCHITECTURE.md](./PROJECT_MAP/02_ARCHITECTURE.md) — 系统架构
- [03_MVP_REQUIREMENTS.md](./PROJECT_MAP/03_MVP_REQUIREMENTS.md) — MVP 需求
- [04_PROMPT_SYSTEM.md](./PROJECT_MAP/04_PROMPT_SYSTEM.md) — Prompt 体系
- [05_DATA_MODELS.md](./PROJECT_MAP/05_DATA_MODELS.md) — 数据模型
- [06_DEVELOPMENT_GUIDE.md](./PROJECT_MAP/06_DEVELOPMENT_GUIDE.md) — 开发指南
- [07_LLM_CLIENT.md](./PROJECT_MAP/07_LLM_CLIENT.md) — LLM 客户端
- [08_CLI_DESIGN.md](./PROJECT_MAP/08_CLI_DESIGN.md) — CLI 设计

### 开发辅助
- [.env.example](./.env.example) — 环境变量模板
- [Makefile](./Makefile) — 开发命令

## 许可

MIT License — 见 [LICENSE](./LICENSE)。

## 禁止方向（产品红线）

- 不要做成"笔记工具"
- 不要做成"知识图谱产品"
- 不要自动打标签
- 不要全自动总结
- 不要过度推荐
