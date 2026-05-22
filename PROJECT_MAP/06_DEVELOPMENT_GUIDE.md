# MuseGent 开发指南

> AI 开发时的核心规范与决策记录

---

## 当前落地说明（2026-04-12）

- `musegent.storage.init` 现在只负责调用 `musegent.storage.database.init_db()`，数据库 schema 以 `database.py` 为唯一来源。
- `config.py` 已显式对齐 `.env.example` 里的环境变量命名，例如 `ANTHROPIC_API_KEY`、`MUSEGENT_DB_PATH`、`MUSEGENT_LOG_LEVEL`。
- 在映射盘或网络盘开发时，SQLite 连接使用内存 journal 模式，避免默认 journal 文件导致的 `disk I/O error`。
- Phase 0/1 当前可直接验证：`python -m musegent add "测试记录"`、`python -m musegent list`、`python -m musegent stats`。
- Phase 2 的 LLM 层设计已调整为多 Provider：Claude、GPT、Qwen、MiniMax、GLM、本地模型，并支持主模型/备用模型配置。
- Phase 2 当前已落地最小可用闭环：`llm/client.py`、`llm/registry.py`、`llm/settings.py`、`llm/service.py`、`llm/healthcheck.py`，以及 `musegent connect` / `musegent config` / `musegent healthcheck`。
- 当前已实现 Anthropic / OpenAI / Qwen / MiniMax / GLM / Local 运行时 adapter、5 个任务 Prompt、重试 / 回退策略，以及 CLI / REPL 的 5 步 AI 结构化捕获。
- 当前后续重点已从 provider 骨架转向更细的路由、评测和健康状态治理。
- CLI 首次接入路径已统一到模型接入向导，让用户自己选择供应商或本地部署接入方式。

---

## 一、项目结构

```
Musegent/
├── gateway/                  # 消息网关层
│   ├── adapters/            # 平台适配器
│   │   ├── __init__.py
│   │   ├── feishu_adapter.py
│   │   ├── weixin_adapter.py
│   │   └── cli_adapter.py
│   ├── normalizer.py         # 消息归一化
│   ├── session.py           # 会话管理
│   ├── guardrails.py        # 安全检查
│   ├── intake.py            # 接入编排
│   └── delivery.py         # 输出投递
├── core/                    # 核心认知处理层
│   ├── __init__.py
│   ├── intent_classifier.py # 意图分类
│   ├── content_understanding.py
│   ├── intent_guess.py
│   ├── context_reconstruction.py
│   ├── relation_extractor.py
│   ├── action_suggestion.py
│   └── orchestrator.py     # 编排器
├── storage/                 # 存储层
│   ├── __init__.py
│   ├── database.py          # SQLite 操作
│   ├── record_store.py      # 记录存储
│   └── blob_storage.py      # 附件存储
├── llm/                     # LLM 调用层
│   ├── __init__.py
│   ├── client.py            # LLM 客户端基类
│   ├── anthropic_client.py  # Claude 实现
│   ├── openai_client.py     # GPT 实现
│   ├── qwen_client.py       # Qwen 实现
│   ├── minimax_client.py    # MiniMax 实现
│   ├── glm_client.py        # GLM 实现
│   ├── local_client.py      # 本地模型 / OpenAI-compatible 实现
│   ├── registry.py          # Provider 注册与实例构建
│   ├── router.py            # 模型路由
│   ├── fallback_policy.py   # 主备模型切换
│   ├── retry_handler.py     # 指数退避重试
│   ├── rate_limiter.py      # 速率限制追踪
│   ├── error_classifier.py  # 错误分类
│   └── prompts/             # Prompt 模板
│       ├── __init__.py
│       ├── system.py        # System Prompt
│       └── tasks/           # 任务 Prompt
│           ├── content_understanding.py
│           ├── intent_guess.py
│           ├── context_hypothesis.py
│           ├── relation_extraction.py
│           └── action_suggestion.py
├── api/                     # API 接口
│   ├── __init__.py
│   ├── llm_routes.py
│   └── record_routes.py
├── config.py                # 配置
├── main.py                  # 入口
└── requirements.txt         # 依赖
```

---

## 二、MVP 开发优先级

### Phase 1：最小闭环（必须先跑通）

1. **CLI Adapter** — 开发调试用
2. **Normalizer** — 统一消息格式
3. **Content Understanding Prompt** — 第一个 Prompt
4. **SQLite Storage** — 最简存储
5. **CLI 端到端** — 手动输入 → AI 理解 → 存储 → 输出

### Phase 2：飞书接入

1. **飞书 Adapter** — 接收消息
2. **Session 管理** — 群聊/私聊
3. **Guardrails** — 限流/去重
4. **飞书 Delivery** — 回发消息

### Phase 2.5：微信接入

1. **微信 Adapter** — 接收消息（iLink API / Long Polling）
2. **微信 Session** — wxid 映射
3. **微信 Delivery** — 回发消息

### Phase 3：完整 AI Pipeline

1. **Intent Guess Prompt**
2. **Context Hypothesis Prompt**
3. **Relation Extraction Prompt**
4. **Action Suggestion Prompt**
5. **Orchestrator** — 串联 5 步

---

## 三、关键开发约束

### 3.1 Prompt 调用约束

```python
# ✅ 正确：5 步拆分执行
result1 = content_understanding(text, link)
result2 = intent_guess(text, result1)
result3 = context_hypothesis(result1, result2)
result4 = relation_extraction(result1, result2)
result5 = action_suggestion(result2, result3)

# ❌ 错误：一个 Prompt 搞定全部
result = full_capture_pipeline(text, link)
```

### 3.2 错误处理约束

```python
# LLM 调用必须带超时和重试
def call_llm(prompt, max_retries=2):
    for i in range(max_retries):
        try:
            return llm_client.complete(prompt, timeout=10)
        except TimeoutError:
            if i == max_retries - 1:
                raise
        except Exception as e:
            logger.error(f"LLM error: {e}")
            raise

# 失败降级：记录原文，不丢数据
try:
    result = ai_pipeline(capture_packet)
except Exception as e:
    logger.error(f"AI pipeline failed: {e}")
    record_original(capture_packet)  # 保留原文
    return fallback_response()  # 友好回执
```

### 3.3 日志约束

```python
# 必须记录的关键节点
logger.info(f"[INBOUND] {message}")
logger.info(f"[NORMALIZED] {inbound_message}")
logger.info(f"[LLM_INPUT] {prompt}")
logger.info(f"[LLM_OUTPUT] {result}")
logger.info(f"[PERSISTENCE] {record_id}")
logger.info(f"[DELIVERY] {success}")
```

---

## 四、测试策略

### 4.1 Prompt Eval 数据集

准备 20 条典型输入：

```python
EVAL_DATASET = [
    {
        "text": "刚看到一个很棒的 agent skill 设计，用 task graph 做 planning",
        "link": "https://example.com/agent-skill",
        "expected_intent": "学习新技术"
    },
    # ... 共 20 条
]
```

### 4.2 验收测试

```python
def test_mvp_criteria():
    # ≥80% 记录生成有效结构
    valid_count = sum(1 for r in results if r.intent and r.summary)
    assert valid_count / len(results) >= 0.8

    # 单次处理 ≤ 5s
    duration = measure(capture_flow, text)
    assert duration <= 5.0

    # 去重生效
    id1 = generate_id(text, link)
    id2 = generate_id(text, link)
    assert id1 == id2
```

---

## 五、配置管理

```python
# config.py
import os

class Config:
    # 数据库
    DB_PATH = os.getenv("MUSEGENT_DB_PATH", "data/musegent.db")

    # LLM
    LLM_PROVIDER = os.getenv("MUSEGENT_LLM_PROVIDER")
    LLM_MODEL = os.getenv("MUSEGENT_LLM_MODEL")
    LLM_FALLBACK_PROVIDER = os.getenv("MUSEGENT_LLM_FALLBACK_PROVIDER")
    LLM_FALLBACK_MODEL = os.getenv("MUSEGENT_LLM_FALLBACK_MODEL")
    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
    QWEN_API_KEY = os.getenv("QWEN_API_KEY")
    MINIMAX_API_KEY = os.getenv("MINIMAX_API_KEY")
    GLM_API_KEY = os.getenv("GLM_API_KEY")
    LOCAL_LLM_BASE_URL = os.getenv("LOCAL_LLM_BASE_URL")
    LLM_CONFIG = os.getenv("MUSEGENT_CONFIG")
    LLM_TIMEOUT = 10

    # 飞书
    FEISHU_APP_ID = os.getenv("FEISHU_APP_ID")
    FEISHU_APP_SECRET = os.getenv("FEISHU_APP_SECRET")
    FEISHU_WEBHOOK_VERIFY_TOKEN = os.getenv("FEISHU_WEBHOOK_VERIFY_TOKEN")

    # 微信
    WEIXIN_APP_ID = os.getenv("WEIXIN_APP_ID")
    WEIXIN_APP_SECRET = os.getenv("WEIXIN_APP_SECRET")

    # 去重窗口（秒）
    DEDUP_WINDOW = 300  # 5 分钟

    # 置信度阈值
    CONFIDENCE_HIGH = 0.8
    CONFIDENCE_MEDIUM = 0.5
```

---

## 六、代码规范

### 6.1 模块导入

```python
# gateway 模块
from gateway.adapters.feishu_adapter import FeishuAdapter
from gateway.normalizer import MessageNormalizer
from gateway.session import SessionManager

# core 模块
from core.orchestrator import CaptureOrchestrator

# storage 模块
from storage.record_store import RecordStore
```

### 6.2 类型提示

```python
from typing import Optional

def process_capture(
    packet: CapturePacket,
    store: RecordStore
) -> StructuredRecord:
    ...
```

---

## 七、调试命令

```bash
# CLI 调试模式
python -m musegent.cli "刚看到一个很棒的 agent skill 设计"

# 运行测试
pytest tests/

# 查看日志
tail -f logs/musegent.log
```

---

## 八、常见问题

| 问题 | 解决 |
|------|------|
| Prompt 输出不稳定 | 增加约束词，限制输出格式 |
| LLM 超时 | 检查网络，增加超时时间 |
| 存储写入失败 | 检查 SQLite 文件权限 |
| 飞书消息接收失败 | 检查 WebSocket 连接 |
