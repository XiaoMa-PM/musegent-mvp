# PROJECT_MAP 项目地图索引

> 本文件夹内容为 AI 开发的核心依据，具有最高优先级。
> 开发任何功能前，必须先阅读本文档索引下的所有文件。

---

## 文件索引

| 文件 | 说明 | 优先级 |
|------|------|--------|
| [01_PROJECT_OVERVIEW.md](./01_PROJECT_OVERVIEW.md) | 项目全局概述、产品定位、核心原则 | **必须阅读** |
| [02_ARCHITECTURE.md](./02_ARCHITECTURE.md) | 系统架构设计、模块划分、数据流 | **必须阅读** |
| [03_MVP_REQUIREMENTS.md](./03_MVP_REQUIREMENTS.md) | MVP 功能需求、验收标准、接口定义 | **必须阅读** |
| [04_PROMPT_SYSTEM.md](./04_PROMPT_SYSTEM.md) | Prompt 体系设计、5 大核心 Prompt | **必须阅读** |
| [05_DATA_MODELS.md](./05_DATA_MODELS.md) | 数据结构、session_key、Schema | 参考 |
| [06_DEVELOPMENT_GUIDE.md](./06_DEVELOPMENT_GUIDE.md) | 开发规范、项目结构、测试策略 | 参考 |
| [07_LLM_CLIENT.md](./07_LLM_CLIENT.md) | LLM 客户端设计（参考 hermes-agent） | 参考 |

---

## 阅读顺序

### 首次开发

1. **01_PROJECT_OVERVIEW.md** — 理解产品是什么、不是什么
2. **02_ARCHITECTURE.md** — 理解系统如何组织
3. **03_MVP_REQUIREMENTS.md** — 理解 MVP 要做什么
4. **04_PROMPT_SYSTEM.md** — 理解核心 AI 能力

### 功能开发

按需查阅：
- 做 Gateway 相关 → 02_ARCHITECTURE.md（Gateway 层）
- 做 AI 处理相关 → 04_PROMPT_SYSTEM.md
- 做存储相关 → 05_DATA_MODELS.md
- 做开发调试 → 06_DEVELOPMENT_GUIDE.md

---

## 核心约束（必须记住）

### 产品红线

```
❌ 不要做成"笔记工具"
❌ 不要做成"知识图谱产品"
❌ 不要自动打标签
❌ 不要全自动总结
❌ 不要过度推荐
```

### AI 硬约束

```
❌ 不允许编造上下文
❌ 不允许泛总结
❌ 不允许信息扩写
```

### MVP 范围

```
必须：飞书接入 / 微信接入 / capture_record / 五字段结构化 / SQLite / 回执
不做：回温 / 周整理 / 知识图谱 / UI / sub-agent
```

---

## 外部参考文档

| 文档 | 位置 | 说明 |
|------|------|------|
| PRD v0.1 | `../RAW/Musegent 产品方案文档（PRD v0.1）.docx` | 产品初稿 |
| PRD V1.0 | `../RAW/Musegent MVP 产品需求文档（PRD V1.0）.docx` | MVP 详细需求 |
| Prompt 体系 | `../RAW/Musegent Prompt体系设计（V1.0）.docx` | Prompt 详细设计 |
| 系统架构 | `../RAW/Musegent 系统架构设计方案（V1.0）.docx` | 架构详细设计 |
| hermes-agent | https://github.com/NousResearch/hermes-agent | LLM/Agent 框架参考 |

---

## 参考借鉴说明

hermes-agent 的以下设计被借鉴：

| 模块 | 借鉴内容 |
|------|---------|
| `smart_model_routing.py` | 模型路由选择 |
| `retry_utils.py` | 指数退避重试 |
| `error_classifier.py` | 错误分类 |
| `rate_limit_tracker.py` | 速率限制追踪 |
| `memory_manager.py` | 记忆管理（V2） |
| `trajectory.py` | 轨迹管理（V2） |

**不借鉴**：Skills 系统、Sub-agent 并行生成、RL 训练环境（MVP 阶段不需要）

---

## 更新记录

| 日期 | 更新内容 |
|------|----------|
| 2026-04-12 | 初始创建项目地图 |
