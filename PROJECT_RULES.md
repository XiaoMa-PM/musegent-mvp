# PROJECT_RULES

MuseGent 项目开发规范与核心决策记录。

---

## 维护记录

- 2026-04-12：Codex 接手后续 MVP 开发与文档维护。
- 2026-04-12：Phase 0/1 工程对齐完成，数据库初始化已收敛为单一 schema 来源。
- 2026-04-12：CLI 已落地 `add/list/stats` 最小闭环，配置层已显式兼容 `.env.example` 里的环境变量命名。
- 2026-04-12：Phase 2 规划升级为多 Provider LLM 架构，支持 Claude、GPT、Qwen、MiniMax、GLM、本地部署模型和备用模型切换，并取消厂商默认主选。
- 2026-04-12：Phase 2 最小可用闭环已落地：6 个 provider 运行时 adapter、5 步结构化捕获、主备模型回退、健康检查，以及 CLI / REPL 的 AI 捕获链路。
- 2026-04-12：Phase 4 完成：recall 单命令实现（commit `d0eec53`）、Gateway IntentClassifier 实现（commit `788c113`），CLI 所有命令全部落地。

---

## 一、产品定位

**MuseGent = 认知流系统 ≠ 笔记工具**

核心不是记录信息，而是：
- 补全"为什么记"
- 理解当时的认知状态
- 在需要时触发回温

---

## 二、MVP 范围约束

### MVP 必须做到
- [ ] 飞书 Bot 接入
- [ ] 统一消息模型
- [ ] capture_record 全流程
- [ ] AI 五字段结构化输出
- [ ] SQLite 存储
- [ ] 标准回执（用户感知"被理解"）

### MVP 禁止做
- [ ] 自动知识图谱
- [ ] 多模态复杂解析（OCR / 语音）
- [ ] UI 系统
- [ ] 周整理
- [ ] 项目触发 resurfacing
- [ ] 多 agent orchestration

---

## 三、AI 能力规范

### 3.1 五步 Pipeline（必须拆分执行）

```
用户输入 → Content Understanding → Intent Guess → Context Hypothesis → Relation Extraction → Action Suggestion
```

**禁止**用一个 Prompt 搞定全部。

### 3.2 输出结构（必须严格一致）

每个 capture_record 必须包含：

| 字段 | 说明 | 约束 |
|------|------|------|
| summary | 最小摘要 | ≤50 字，不扩写 |
| intent | 用户意图 | "为什么记" |
| context_hypothesis | 语境推测 | 高置信直接补全，中置信用"你可能是因为..."，低置信要求用户确认 |
| related_topics | 关联主题 | 最少但有用 |
| action_suggestions | 行动建议 | 1-2 个具体下一步 |

### 3.3 三条硬约束

```
❌ 不允许编造上下文
❌ 不允许泛总结
❌ 不允许信息扩写
```

### 3.4 置信度策略

- 高置信（>0.8）：直接补全
- 中置信（0.5-0.8）：用"你可能是因为……"
- 低置信（<0.5）：要求用户补充确认

### 3.5 LLM 接入约束

- LLM 层必须按 Provider Adapter 设计，禁止把调用逻辑写死到单一厂商。
- Phase 2 规划接入的 provider 包括：Anthropic Claude、OpenAI GPT、Qwen、MiniMax、GLM、本地部署模型。
- 首次使用必须先进入模型接入向导，由用户选择供应商或本地接入方式；禁止把 Anthropic 或 OpenAI 写成产品默认主选。
- 必须支持主模型与备用模型配置；备用模型是独立的第二模型，可来自任意厂商或本地部署。
- 主模型出现超时、鉴权失败、服务不可用、结构化解析失败等异常时，允许自动切换备用模型。
- 本地部署模型优先兼容 OpenAI-compatible HTTP 接口，便于接入 Ollama、vLLM、LM Studio 等运行时。
- 模型路由、厂商鉴权、失败降级、重试策略都属于 LLM Client 层职责，不应散落到 Gateway、Core 或 CLI 层。

---

## 四、系统架构约束

### 4.1 分层职责

| 层 | 职责 | 不做 |
|----|------|------|
| Channel | 用户触达入口 | 业务逻辑 |
| Gateway | 消息接入、协议归一化、去重、限流 | LLM 处理、业务判断 |
| Core | 认知处理与存储逻辑 | 平台协议 |
| Storage | 结构化存储、附件、检索索引 | 业务逻辑 |

### 4.2 Gateway 模块约束

```
gateway/
├── adapters/          # 平台接入（feishu / weixin / cli）
├── normalizer/         # 统一消息结构
├── session/            # 会话归一化
├── guardrails/         # 安全保护（限流、去重）
├── intake/             # 接入编排
└── delivery/           # 输出格式化
```

### 4.3 Core 模块约束

```
core/
├── Content Understanding Engine  ← MuseGent capture 核心
├── Intent Guess Engine           ← why_saved，核心能力
├── Context Reconstruction Engine
├── Relation Extractor
├── Action Suggestion Engine
└── Persistence Orchestrator

gateway/
└── Intent Classifier             ← 意图分类（capture_record / recall_query / search_existing）
                                   注意：此组件属于 Gateway 层，不在 Core 层
                                   它在消息归一化后、业务逻辑分发前执行
                                   将在 Phase 5 飞书接入前实现
```

### 4.4 会话 Key 规则

```
DM: platform:dm:{chat_id}:{user_id}
Group 用户隔离: platform:group:{chat_id}:{user_id}
Group 共享: platform:group:{chat_id}:shared
```

**原则**：MuseGent 默认群里按用户隔离，因为产品目标是"个人认知流"，不是群认知流。

---

## 五、数据存储规范

### 5.1 Record Store

```sql
CaptureRecord {
    id: hash(original_text + link)
    original_text: str
    link: str | null
    summary: str
    intent: str
    context_hypothesis: str
    related_topics: list[str]
    action_suggestions: list[str]
    confidence: float
    status: "confirmed" | "pending"
    platform_metadata: dict
    created_at: timestamp
}
```

### 5.2 去重规则

- 唯一键：`hash(original_text + link)`
- 去重窗口：5 分钟
- 使用 `message_id + content hash` 双保险

### 5.3 存储选型

| 阶段 | 方案 |
|------|------|
| MVP | SQLite + 本地文件夹 |
| V2 | Postgres + pgvector + OSS/S3 |

---

## 六、接口规范

### 6.1 LLM 接口

```
POST /llm/structure
请求：{ text, link, platform, user_id }
响应：{ summary, intent, context_hypothesis, related_topics, action_suggestions, confidence }
```

### 6.2 存储接口

```
POST /record/create
```

---

## 七、错误处理与降级

### 7.1 LLM 失败

- 也要记录原文
- 回执改为："已记录原始内容，AI 解析暂时失败"

### 7.2 日志要求

至少记录：
- inbound message
- normalized message
- llm input/output
- persistence result
- delivery result

### 7.3 权限控制

- 飞书群聊：默认 @mention 才处理
- 微信群聊：默认 disabled，后续 allowlist 开启

---

## 八、回温系统规范（V2）

回温三种类型：
- **回忆型**："我之前记过什么？"
- **还原型**："我当时为什么记？"
- **推进型**："这件事现在怎么推进？"

### V2 回温能力

- [ ] recall_query
- [ ] 时间线视图
- [ ] weekly digest
- [ ] embedding 检索
- [ ] 用户补充上下文
- [ ] 关联记录推荐
- [ ] 任务触发 resurfacing
- [ ] failed 记录异步重试队列（LLM 故障恢复后自动重跑 pending/failed 状态记录）

---

## 九、部署规范

### MVP 阶段

- 单体本地部署
- 一个 repo，内部分模块
- 不拆微服务

### V2 阶段

可拆分为：
- gateway-service
- core-service
- retrieval-service
- scheduler-service

---

## 十、禁止方向（产品红线）

```
❌ 不要做成"笔记工具"
❌ 不要做成"知识图谱产品"
❌ 不要自动打标签
❌ 不要全自动总结
❌ 不要过度推荐
```

**结果**：噪音 + 幻觉污染 → 认知库污染

---

## 十一、版本管理规范

### 11.1 Git 使用规则

每个阶段完成后**必须**进行 Git 提交，格式：

```bash
git add -A
git commit -m "feat: <阶段名称> 完成"
```

**禁止**：
- 不要在未完成阶段的情况下提交
- 不要提交包含 `print("debug...")` 的代码
- 不要提交临时测试代码

### 11.2 提交信息规范

```
feat: Phase X 完成
fix: 修复 XXX 问题
docs: 更新文档
refactor: 重构 XXX
```

### 11.3 分支策略

- MVP 开发阶段使用 `master` / `main` 单分支
- 每个 Phase 完成后提交 tag（可选）

### 11.4 验收与提交绑定

每个 Phase 的验收标准达成后，立即执行 Git 提交，确保版本历史与开发进度同步。
