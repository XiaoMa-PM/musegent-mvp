# MuseGent 系统架构设计

> 基于 RAW/Musegent 系统架构设计方案（V1.0）

---

## 一、总体架构

```
┌─────────────────────────────────────────────────────────────┐
│                        Channel 层                            │
│              飞书 Bot / 微信 / CLI（调试）                     │
├─────────────────────────────────────────────────────────────┤
│                    Messaging Gateway 层                      │
│              (统一接入中台，负责协议归一化)                      │
├─────────────────────────────────────────────────────────────┤
│                      Musegent Core 层                        │
│              (产品护城河，认知处理核心)                          │
├─────────────────────────────────────────────────────────────┤
│                       LLM Client 层                          │
│           (统一 LLM 抽象，支持多模型路由)                        │
├─────────────────────────────────────────────────────────────┤
│                       Storage 层                             │
│          Record Store / Blob Storage / Retrieval Index       │
└─────────────────────────────────────────────────────────────┘
```

---

## 二、Channel 层

### 职责
用户触达入口，**不承载业务逻辑**。

### 支持渠道

| 渠道 | 角色 | 协议 |
|------|------|------|
| 飞书 Bot | MVP 主入口 | WebSocket 事件订阅 |
| 个人微信 | MVP 第二入口（必须） | iLink API / long polling |
| CLI | 开发调试入口 | 标准输入输出 |

### 设计原则
- 用户不需要思考"丢哪里"，减少记录决策成本
- 各渠道能力不同，但对内必须映射成统一消息模型

---

## 三、Messaging Gateway 层

### 3.1 总职责

```
接收各平台消息 → 统一为内部消息格式 → 做会话/去重/权限/限流 → 交给 Core → 回发结果
```

### 3.2 模块结构

```
gateway/
├── adapters/           # 平台接入适配
│   ├── feishu_adapter.py
│   ├── weixin_adapter.py
│   └── cli_adapter.py
├── normalizer/          # 统一消息结构
├── session/            # 会话归一化
├── guardrails/          # 安全保护（限流/去重）
├── intake/              # 接入编排（意图分类/链接抽取）
└── delivery/            # 输出格式化
```

### 3.3 各模块职责

| 模块 | 职责 | 不做 |
|------|------|------|
| adapters | 连接平台、接收原始事件、解析字段、交给 normalizer | LLM 处理、业务判断、存储 |
| normalizer | 字段标准化、时间格式统一、平台特定消息映射、附件元数据抽取 | 业务逻辑 |
| session | 构建 session_key、维护消息窗口、处理 context_token、群聊上下文隔离 | 业务逻辑 |
| guardrails | allowlist/denylist、rate limiting、幂等处理、replay protection、payload size limit | 业务逻辑 |
| intake | 意图分类、链接抽取、附件处理、组装 CapturePacket、投递给 Core | 存储 |
| delivery | 格式化文案、长消息分块、重试、失败降级、回执统一样式 | 业务逻辑 |

### 3.4 session_key 规则

```
DM: platform:dm:{chat_id}:{user_id}
Group 用户隔离: platform:group:{chat_id}:{user_id}
Group 共享: platform:group:{chat_id}:shared
```

**原则**：默认群里按用户隔离，因为产品目标是"个人认知流"，不是群认知流。

---

## 四、Musegent Core 层

### 4.1 总职责

```
内容理解 / 意图推测 / 语境补全 / 关联主题提取 / 行动建议生成 / 写入记录 / 回温检索
```

### 4.2 模块结构

```
core/
├── Intent Classifier          # 意图分类
├── Content Understanding Engine  # 内容理解
├── Intent Guess Engine        # why_saved（核心能力）
├── Context Reconstruction Engine  # 语境重建
├── Relation Extractor         # 关联提取
├── Action Suggestion Engine   # 行动建议
└── Persistence Orchestrator   # 持久化编排
```

### 4.3 意图分类（Intent Classifier）

| 类别 | 说明 | MVP 支持 |
|------|------|----------|
| capture_record | 记录捕获 | ✅ 必须 |
| recall_query | 回温查询 | V2 |
| search_existing | 搜索已有 | V2 |
| append_context | 补充语境 | V2 |
| weekly_digest_trigger | 周整理触发 | V2 |
| unsupported_command | 不支持命令 | ✅ |

### 4.4 AI 输出结构（capture_record）

每个记录必须包含：

| 字段 | 说明 | 约束 |
|------|------|------|
| summary | 最小摘要 | ≤50 字，不扩写 |
| intent | 用户意图/"为什么记" | 核心能力 |
| context_hypothesis | 语境推测 | 置信度控制 |
| related_topics | 关联主题 | 最少但有用 |
| action_suggestions | 行动建议 | 1-2 个具体下一步 |
| confidence | 置信度 | 0.0-1.0 |

### 4.5 置信度策略

| 置信度 | 范围 | 策略 |
|--------|------|------|
| 高 | > 0.8 | 直接补全 |
| 中 | 0.5-0.8 | 用"你可能是因为……" |
| 低 | < 0.5 | 要求用户补充确认 |

---

## 五、LLM Client 层

### 5.1 总职责

```
Prompt 与模型调用解耦 / 统一抽象 / 多 Provider 接入 / 主备模型切换 / 失败重试
```

### 5.2 模块结构

```
llm/
├── client.py          # LLM 客户端抽象（核心）
├── prompts.py         # Prompt 模板管理
├── models/            # 模型实现
│   ├── anthropic.py   # Claude 实现
│   ├── openai.py      # GPT 实现
│   ├── qwen.py        # Qwen 实现
│   ├── minimax.py     # MiniMax 实现
│   ├── glm.py         # GLM 实现
│   └── local.py       # 本地模型 / OpenAI-compatible 实现
├── registry.py        # Provider 注册与实例构建
├── router.py          # 模型路由
└── fallback_policy.py # 主模型 / 备用模型切换
```

### 5.3 LLMClient 抽象

```python
class LLMClient(ABC):
    """LLM 客户端抽象"""

    @abstractmethod
    def complete(self, prompt: str, **kwargs) -> str:
        """同步 completion"""
        pass

    @abstractmethod
    async def acomplete(self, prompt: str, **kwargs) -> str:
        """异步 completion"""
        pass

    @abstractmethod
    def structured_output(
        self, prompt: str, schema: dict, **kwargs
    ) -> dict:
        """结构化输出（JSON）"""
        pass

    @property
    @abstractmethod
    def name(self) -> str:
        """模型名称"""
        pass
```

### 5.4 调用约束

| 约束 | 值 | 说明 |
|------|-----|------|
| 超时 | 10s | 单次调用超时 |
| 重试次数 | 2 | 超时/失败重试 |
| 最大 tokens | 1024 | MVP 阶段限制输出长度 |

### 5.5 Provider 范围

| Provider | 规划模型 | 说明 |
|------|------|------|
| Anthropic | Claude | 高质量推理与结构化输出 |
| OpenAI | GPT | 通用高质量模型 |
| Qwen | Qwen 系列 | 国产模型接入 |
| MiniMax | MiniMax 系列 | 国产模型接入 |
| GLM | GLM 系列 | 国产模型接入 |
| Local | 本地部署模型 | Ollama / vLLM / LM Studio / OpenAI-compatible |

### 5.6 模型路由与降级策略

| 场景 | 主模型 | 备用模型 | 说明 |
|------|------|------|------|
| Content Understanding | 可配置 | 可配置 | 允许轻量模型优先 |
| Intent Guess | 可配置 | 可配置 | 核心能力，优先高质量模型 |
| Context Hypothesis | 可配置 | 可配置 | 需要推理能力 |
| Relation Extraction | 可配置 | 可配置 | 允许低成本模型 |
| Action Suggestion | 可配置 | 可配置 | 需要规划与表达 |

### 5.7 失败降级

```
调用失败 → 重试 2 次
    ↓ 主模型仍失败
切换备用模型
    ↓ 备用模型仍失败
记录原文 + 回执："已记录原始内容，AI 解析暂时失败"
```

---

## 六、Storage 层

### 6.1 三类存储

| 存储 | 说明 | MVP | V2 |
|------|------|-----|-----|
| Record Store | 结构化记录主表 | SQLite | Postgres |
| Blob Storage | 附件/图片/语音原文件 | 本地文件夹 | OSS/S3 |
| Retrieval Index | 检索索引 | 关键词 | pgvector |

### 6.2 Record 数据结构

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
    confidence: float          # 置信度 0.0-1.0
    status: "confirmed" | "pending"  # 确认状态
    platform_metadata: dict    # 平台元数据
    created_at: timestamp
    updated_at: timestamp
}
```

### 6.3 去重规则

- **唯一键**：`hash(original_text + link)`
- **去重窗口**：5 分钟
- **双保险**：`message_id + content hash`

---

## 七、统一消息模型

### 6.1 InboundMessage

```python
InboundMessage {
    message_id: str           # 平台消息 ID
    platform: str             # feishu / weixin / cli
    session_key: str          # 统一会话标识
    user_id: str
    chat_id: str
    content: str              # 消息文本
    link: str | null          # 抽取的链接
    mention: bool             # 是否 @ 触发
    timestamp: datetime
    raw: dict                 # 原始消息
}
```

### 6.2 CapturePacket（传递给 Core）

```python
CapturePacket {
    session_key: str
    user_id: str
    original_text: str
    link: str | null
    platform: str
    timestamp: datetime
}
```

---

## 八、数据流

### 7.1 MVP Capture 数据流

```
用户发送消息（飞书/微信）
    ↓
Gateway adapters 接收原始事件
    ↓
normalizer 转换为 InboundMessage
    ↓
session 构建 session_key
    ↓
guardrails 做安全检查（限流/去重）
    ↓
intake 提取 link，组装 CapturePacket
    ↓
Core Intent Classifier 分类（固定为 capture_record）
    ↓
Core 5-step Pipeline:
  Content Understanding → Intent Guess → Context Hypothesis → Relation Extraction → Action Suggestion
    ↓
Persistence Orchestrator 写入 Storage
    ↓
delivery 格式化回执
    ↓
回发原平台（飞书/微信）
```

### 7.2 回温数据流（V2）

```
用户发起 recall_query
    ↓
Intent Classifier 识别为 recall_query
    ↓
Retrieval Index 查询相关记录
    ↓
Context Reconstruction 还原当时语境
    ↓
delivery 返回对话式结果
```

---

## 八、部署决策

### MVP 阶段

```
一个 repo，单体服务，内部分模块
原因：并发极低、模块边界比物理拆分更重要、开发效率高、调试简单
```

### V2 阶段（可拆分）

```
gateway-service    # 消息接入
core-service       # 认知处理
retrieval-service  # 检索
scheduler-service  # 调度（周整理/回温触发）
```

---

## 九、安全与可靠性

### 9.1 失败降级

| 失败场景 | 处理方式 |
|----------|----------|
| LLM 失败 | 记录原文，回执："已记录原始内容，AI 解析暂时失败" |
| 存储失败 | 重试 3 次，失败告警 |
| 发送失败 | 重试队列 |

### 9.2 日志要求

必须记录：
- inbound message
- normalized message
- llm input/output
- persistence result
- delivery result

### 9.3 权限控制

| 渠道 | 策略 |
|------|------|
| 飞书群聊 | 默认 @mention 才处理 |
| 微信群聊 | 默认 disabled，后续 allowlist 开启 |

---

## 十一、微信接入设计

### 11.1 接入方式

| 方式 | 说明 | 适用场景 |
|------|------|----------|
| iLink API | 第三方微信消息API | 正式接入 |
| Long Polling | 轮询拉取消息 | 开发调试 |

### 11.2 微信适配器职责

```python
# gateway/adapters/weixin_adapter.py

WeixinAdapter {
    职责:
        - 连接微信消息服务
        - 接收原始消息事件
        - 解析字段（msg_id, content, from_wxid, to_wxid）
        - 转换为 InboundMessage
        - 处理 context_token

    不做:
        - LLM 处理
        - 业务判断
        - 存储
}
```

### 11.3 session_key 规则（微信）

```
DM: weixin:dm:{wxid}
```

### 11.4 权限控制

```
微信群聊: 默认 disabled，后续 allowlist 开启
微信私聊: 默认 enabled
```

---

## 十二、参考借鉴（hermes-agent）

> 参考 https://github.com/NousResearch/hermes-agent 的优秀设计

### 12.1 借鉴的设计模式

| hermes-agent 模块 | 借鉴设计 | 落地位置 |
|------------------|-----------|---------|
| `smart_model_routing.py` | 模型路由选择 | → llm/router.py |
| `retry_utils.py` | 指数退避重试 | → llm/client.py |
| `error_classifier.py` | 错误分类 | → core/orchestrator.py |
| `rate_limit_tracker.py` | 速率限制追踪 | → llm/client.py |
| `memory_manager.py` | 记忆存储/检索/遗忘 | → storage/recall.py (V2) |
| `trajectory.py` | 轨迹管理 | → storage/history.py (V2) |

### 12.2 不借鉴的设计（MVP 阶段）

```
❌ Skills 系统 — 太复杂，MVP 不需要
❌ Sub-agent 并行生成 — RAW 明确说 V2 才做
❌ RL 训练环境 — 不适用于 MuseGent
❌ 多环境后端部署 — MVP 单体部署即可
```

### 12.3 最小迁移原则

```
MVP 阶段: 只借鉴错误处理和重试机制
V2 阶段: 借鉴记忆系统和轨迹管理
不要过度设计: 每个模块先做减法，再按需添加
```

---

## 十三、V2 扩展方向

| 功能 | 说明 |
|------|------|
| recall_query | 对话式回温 |
| 时间线视图 | 按时间回看记录 |
| weekly digest | 每周整理 |
| embedding 检索 | 语义搜索 |
| 用户补充上下文 | 手动补全语境 |
| 关联记录推荐 | 智能关联 |
| 任务触发 resurfacing | 主动提醒 |
| sub-agent 并行处理 | 多任务分流 |
