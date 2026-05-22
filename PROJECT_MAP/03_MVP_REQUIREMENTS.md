# MuseGent MVP 产品需求文档

> 基于 RAW/Musegent MVP 产品需求文档（PRD V1.0）

---

## 一、MVP 目标

### 1.1 目标定义

让用户在任意时刻（飞书/微信）发送一句"想法 + 链接"，系统能：
1. 自动理解内容
2. 推测"为什么记录"
3. 给出结构化结果
4. 存储
5. 返回确认

### 1.2 成功标准（验收 KPI）

| KPI | 目标 |
|-----|------|
| 结构化有效率 | ≥80% 记录生成有效结构（有 intent + summary） |
| 用户感知 | 用户感知"被理解"（主观评价） |
| 单次处理时延 | ≤ 5s |
| 去重生效 | 无重复记录 |

---

## 二、用户与场景

### 2.1 目标用户

- AI 产品经理
- Agent 工程师
- 高信息密度学习者

### 2.2 核心使用场景（唯一场景）

**场景：灵感记录**

用户在飞书/微信发送：
```
想法 + 链接（可选）
```

---

## 三、核心功能（仅 MVP 范围）

### 功能一：消息捕获（Capture）

#### 输入来源
| 渠道 | 优先级 | 说明 |
|------|--------|------|
| 飞书 Bot | 必须 | MVP 主入口 |
| 微信 | 必须 | 第二入口（同时支持） |

#### 支持消息类型
- 文本消息
- 链接（需抽取）

#### 处理逻辑
```
接收消息 → 提取链接 → 构建 CapturePacket → 投递给 Core
```

---

### 功能二：AI 结构化处理（核心）

#### 输入
```
{
    text: str,      # 用户输入文本
    link: str|null, # 抽取的链接
    platform: str,  # feishu / weixin
    user_id: str
}
```

#### 输出结构（必须严格一致）

```json
{
    "summary": "字符串，最大50字",
    "intent": "字符串，用户为什么记这条",
    "context_hypothesis": "字符串，推测用户当时语境",
    "related_topics": ["字符串列表，最多3个"],
    "action_suggestions": ["字符串列表，最多2个"],
    "confidence": 0.0-1.0
}
```

#### 字段定义

| 字段 | 说明 | 约束 |
|------|------|------|
| summary | 最小摘要 | ≤50 字，不扩写 |
| intent | why_saved | 用户为什么记这条 |
| context_hypothesis | 语境推测 | 高置信直接补全，中置信"你可能是因为..."，低置信要求确认 |
| related_topics | 关联主题 | 最少但有用，最多 3 个 |
| action_suggestions | 行动建议 | 1-2 个具体下一步 |
| confidence | 置信度 | 0.0-1.0 |

#### Prompt 约束（必须）

| 规则 | 说明 |
|------|------|
| 不允许编造事实 | 只基于输入内容推断 |
| 不确定 → 用"你可能是因为…" | 不要编造 |
| 不生成长文本 | 每个字段 ≤ 50 字 |
| 不泛总结 | 只提取最小必要信息 |

#### 示例

**用户输入**：
```
「刚看到一个很棒的 agent skill 设计，用 task graph 做 planning，等下要研究下」
链接: https://example.com/agent-skill
```

**AI 输出**：
```json
{
    "summary": "Agent skill 设计方案，使用 task graph 做 planning",
    "intent": "学习新技术方案，可能用于当前项目参考",
    "context_hypothesis": "正在研究 Agent 架构，需要 planning 能力参考",
    "related_topics": ["agent skill", "task graph", "planning"],
    "action_suggestions": ["研究 task graph 实现", "评估用于当前项目可能性"],
    "confidence": 0.85
}
```

---

### 功能三：存储（Storage）

#### 数据结构

```python
CaptureRecord {
    id: str                    # hash(original_text + link)
    original_text: str          # 原始输入
    link: str | null           # 来源链接
    summary: str               # AI 摘要
    intent: str                # why_saved
    context_hypothesis: str    # 语境推测
    related_topics: list[str] # 关联主题
    action_suggestions: list[str]  # 行动建议
    confidence: float          # 置信度
    status: "confirmed" | "pending"  # 确认状态
    platform_metadata: dict    # 平台元数据
    created_at: timestamp
}
```

#### 存储要求

| 要求 | 说明 |
|------|------|
| 数据库 | SQLite（MVP） |
| 唯一键 | hash(original_text + link) |
| 去重窗口 | 5 分钟 |

---

### 功能四：结果回执（极重要）

#### 返回格式（必须统一）

```
✅ 已记录

[summary]

💡 为什么记：[intent]
🔗 语境：[context_hypothesis]
📎 关联：[related_topics]
🎯 下一步：[action_suggestions]
```

#### 设计原则

| 原则 | 说明 |
|------|------|
| 让用户感知"被理解" | 回执要像助理，不是机器输出 |
| 不要像机器输出 | 避免纯 JSON 展示 |
| 控制在 6 行以内 | 简洁 |

---

## 四、系统模块拆分

### 4.1 模块职责

| 模块 | 职责 |
|------|------|
| gateway/ | 接收飞书消息，转换统一格式 |
| intake/ | 分类（固定为 capture_record），提取 link |
| llm/ | prompt 调用，输出结构化 JSON |
| storage/ | SQLite 写入，去重 |
| delivery/ | 格式化返回文本，回发飞书 |

### 4.2 接口定义

#### LLM 接口

```
POST /llm/structure

请求：
{
    "text": "用户输入文本",
    "link": "链接或null",
    "platform": "feishu",
    "user_id": "用户ID"
}

响应：
{
    "summary": "...",
    "intent": "...",
    "context_hypothesis": "...",
    "related_topics": [...],
    "action_suggestions": [...],
    "confidence": 0.85
}
```

#### 存储接口

```
POST /record/create
```

---

## 五、验收标准（必须全部满足）

| # | 标准 | 验证方式 |
|---|------|----------|
| 1 | 能从飞书发送消息 | 实际发送测试 |
| 2 | 能从微信发送消息 | 实际发送测试 |
| 3 | 能返回结构化结果 | 检查 JSON 输出 |
| 4 | 能写入数据库 | 查询 SQLite |
| 5 | 能避免重复记录 | 5 分钟内发相同内容测试 |
| 6 | AI 输出字段完整 | 5 个字段都有值 |

---

## 六、非功能要求

| 要求 | 说明 |
|------|------|
| 处理时延 | ≤ 5s（从收到消息到返回结果） |
| 可用性 | MVP 内部使用，不做高可用 |
| 监控 | 至少日志记录关键节点 |

---

## 七、MVP 不做清单

| 功能 | 原因 |
|------|------|
| 回温系统 | V2 功能 |
| 周整理 | V2 功能 |
| 复杂 UI | 不是产品核心 |
| 知识图谱 | 产品红线，禁止 |
| 多模态解析 | MVP 极简 |
