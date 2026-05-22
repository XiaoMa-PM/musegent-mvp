# MuseGent 数据模型设计

---

## 一、核心数据结构

### 1.1 InboundMessage（网关内部消息）

```python
InboundMessage {
    message_id: str           # 平台消息 ID
    platform: str             # feishu / weixin / cli
    session_key: str          # 统一会话标识
    user_id: str              # 用户 ID
    chat_id: str              # 会话 ID
    content: str               # 消息文本
    link: str | null          # 抽取的链接
    mention: bool             # 是否 @ 触发
    timestamp: datetime       # 时间戳
    raw: dict                 # 原始消息（用于调试）
}
```

### 1.2 CapturePacket（传递给 Core 的数据包）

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

### 1.3 StructuredRecord（AI 结构化结果）

```python
StructuredRecord {
    summary: str               # 最小摘要 ≤50字
    intent: str                # why_saved
    context_hypothesis: str    # 语境推测
    related_topics: list[str] # 关联主题 ≤3个
    action_suggestions: list[str]  # 行动建议 ≤2个
    confidence: float          # 置信度 0.0-1.0
}
```

### 1.4 CaptureRecord（存储记录，完整数据）

```python
CaptureRecord {
    id: str                    # hash(original_text + link)，唯一键
    original_text: str         # 原始输入
    link: str | null          # 来源链接
    summary: str               # AI 摘要
    intent: str                # why_saved
    context_hypothesis: str   # 语境推测
    related_topics: list[str] # 关联主题
    action_suggestions: list[str]  # 行动建议
    confidence: float         # 置信度
    status: str               # "confirmed" | "pending" | "failed"
    platform_metadata: dict   # 平台特定数据
    created_at: datetime      # 创建时间
    updated_at: datetime      # 更新时间
}
```

---

## 二、session_key 规则

### 2.1 格式定义

| 类型 | 格式 | 说明 |
|------|------|------|
| DM | `platform:dm:{chat_id}:{user_id}` | 私聊 |
| Group 用户隔离 | `platform:group:{chat_id}:{user_id}` | 群里按用户隔离 |
| Group 共享 | `platform:group:{chat_id}:shared` | 群里共享（暂不支持） |

### 2.2 设计原则

- MuseGent 默认群里按用户隔离
- 因为产品目标是"个人认知流"，不是群认知流
- session 用于上下文管理，不影响存储（存储以 user_id 为主键）

---

## 三、platform_metadata 结构

```python
platform_metadata: {
    # 飞书
    "feishu": {
        "message_id": str,
        "chat_id": str,
        "sender_nickname": str,
        "is_mentioned": bool
    },
    # 微信
    "weixin": {
        "msg_id": str,
        "wx_id": str
    }
}
```

---

## 四、去重策略

### 4.1 唯一键生成

```python
import hashlib

def generate_record_id(original_text: str, link: str | null) -> str:
    content = f"{original_text}|{link or ''}"
    return hashlib.sha256(content.encode()).hexdigest()[:16]
```

### 4.2 去重窗口

- **时间窗口**：5 分钟
- **判断逻辑**：5 分钟内相同 `hash(original_text + link)` 视为重复

---

## 五、置信度状态映射

| confidence 范围 | status | 处理 |
|-----------------|--------|------|
| > 0.8 | confirmed | 直接确认 |
| 0.5 - 0.8 | pending | 用"你可能是因为……"回执 |
| < 0.5 | pending | 要求用户确认 |

---

## 六、数据库 Schema（SQLite MVP）

```sql
CREATE TABLE capture_records (
    id TEXT PRIMARY KEY,           -- hash(original_text + link)
    original_text TEXT NOT NULL,
    link TEXT,
    summary TEXT,
    intent TEXT,
    context_hypothesis TEXT,
    related_topics TEXT,            -- JSON 数组
    action_suggestions TEXT,        -- JSON 数组
    confidence REAL DEFAULT 0.0,
    status TEXT DEFAULT 'pending',  -- confirmed / pending / failed
    platform_metadata TEXT,          -- JSON
    created_at TEXT NOT NULL,       -- ISO timestamp
    updated_at TEXT NOT NULL        -- ISO timestamp
);

CREATE INDEX idx_user_id ON capture_records(user_id);
CREATE INDEX idx_created_at ON capture_records(created_at);
CREATE INDEX idx_status ON capture_records(status);
```

---

## 七、JSON 序列化约束

| 字段 | 类型 | JSON 表示 |
|------|------|-----------|
| related_topics | list[str] | JSON 数组字符串 |
| action_suggestions | list[str] | JSON 数组字符串 |
| platform_metadata | dict | JSON 对象字符串 |
| created_at | datetime | ISO 8601 字符串 |
