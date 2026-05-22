# MuseGent LLM Client 设计

> 参考 hermes-agent (NousResearch) 的优秀设计，适配 MuseGent MVP 需求

---

## 当前生效设计（2026-04-12）

若本文后续旧示例与本节冲突，以本节为准。

- 当前代码已完成 Phase 2 的最小可用闭环：`LLMClient` 抽象、`Provider Registry`、持久化主/备模型配置、Anthropic / OpenAI / Qwen / MiniMax / GLM / Local 运行时 adapter、5 个任务 Prompt、重试 / 回退、`healthcheck`，以及 `musegent add` / REPL 的 5 步 AI 结构化捕获。
- 当前更值得继续推进的方向已经不是 provider 骨架，而是更细的任务路由、Prompt 评测和健康状态治理。

### 1. 设计原则

- 不预设 Anthropic、OpenAI 或任何厂商为默认主选。
- 首次使用时进入模型接入向导，交互风格参考 `Claude Code` / `OpenCode` / 同类 CLI。
- 用户在向导中主动选择接入方式：
  - Claude
  - GPT
  - Qwen
  - MiniMax
  - GLM
  - 本地部署模型
- 用户完成首选模型配置后，可继续配置“备用模型”。
- 备用模型是独立的第二模型，可来自任意厂商或本地部署，用于主模型异常时自动回退。

### 2. Provider 范围

| Provider | 说明 |
|------|------|
| Anthropic | Claude 系列 |
| OpenAI | GPT 系列 |
| Qwen | 阿里系模型 |
| MiniMax | MiniMax 系列 |
| GLM | 智谱 GLM 系列 |
| Local | Ollama / vLLM / LM Studio / OpenAI-compatible server |

### 3. 配置要求

```env
# 主模型
MUSEGENT_LLM_PROVIDER=
MUSEGENT_LLM_MODEL=

# 备用模型
MUSEGENT_LLM_FALLBACK_PROVIDER=
MUSEGENT_LLM_FALLBACK_MODEL=

# 本地模型
LOCAL_LLM_BASE_URL=
LOCAL_LLM_API_KEY=
```

### 4. 路由与回退

- 正常情况下按任务路由使用主模型。
- 主模型出现超时、鉴权失败、服务不可用、结构化输出异常等问题时，先执行重试。
- 主模型重试后仍异常，则自动回退到备用模型。
- 备用模型仍失败，则按 MVP 降级策略保留原文并返回友好回执。

### 5. 实施顺序

1. 先完成 Provider-neutral 的 `LLMClient` 抽象。
2. 再实现首次接入向导所需的配置模型与 Provider Registry。
3. 当前已接入 Claude / GPT / Qwen / MiniMax / GLM / Local runtime adapter。
4. 当前已具备主备模型切换与健康检查，后续重点转向更细的路由与评测。

---

## 一、设计目标

```
Prompt 与模型调用解耦 / 统一抽象 / 智能路由 / 健壮重试 / 成本可控
```

---

## 二、模块结构

```
llm/
├── __init__.py
├── client.py          # LLM 客户端抽象基类
├── anthropic_client.py  # Claude 实现
├── openai_client.py    # GPT 实现（备选）
├── router.py         # 模型路由（根据任务类型选择模型）
├── rate_limiter.py   # 速率限制追踪
├── retry_handler.py  # 指数退避重试
├── error_classifier.py  # 错误分类
└── prompts/          # Prompt 模板
    ├── __init__.py
    ├── system.py     # System Prompt 模板
    └── tasks/        # 任务 Prompt
        ├── content_understanding.py
        ├── intent_guess.py
        ├── context_hypothesis.py
        ├── relation_extraction.py
        └── action_suggestion.py
```

---

## 二、核心抽象：LLMClient

```python
from abc import ABC, abstractmethod
from typing import Optional

class LLMClient(ABC):
    """LLM 客户端抽象基类"""

    @abstractmethod
    def complete(
        self,
        prompt: str,
        *,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        timeout: int = 10,
        **kwargs
    ) -> str:
        """
        同步 completion 调用

        Args:
            prompt: 提示词
            max_tokens: 最大输出 tokens
            temperature: 温度参数
            timeout: 超时秒数

        Returns:
            LLM 响应文本
        """
        pass

    @abstractmethod
    async def acomplete(
        self,
        prompt: str,
        *,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        timeout: int = 10,
        **kwargs
    ) -> str:
        """异步 completion 调用"""
        pass

    @abstractmethod
    def structured_output(
        self,
        prompt: str,
        schema: dict,
        *,
        max_tokens: int = 1024,
        timeout: int = 10,
        **kwargs
    ) -> dict:
        """
        结构化输出（JSON）

        Args:
            prompt: 提示词
            schema: 输出 JSON Schema

        Returns:
            解析后的 dict
        """
        pass

    @property
    @abstractmethod
    def name(self) -> str:
        """模型名称"""
        pass

    @abstractmethod
    def count_tokens(self, text: str) -> int:
        """计算 token 数量"""
        pass
```

---

## 三、Anthropic Client 实现

```python
# llm/anthropic_client.py

import anthropic
from typing import Optional

class AnthropicClient(LLMClient):
    """Anthropic Claude 客户端"""

    def __init__(
        self,
        api_key: str,
        model: str = "claude-sonnet-4-20250514",
        base_url: Optional[str] = None,
    ):
        self.client = anthropic.Anthropic(
            api_key=api_key,
            base_url=base_url,
        )
        self._model = model

    def complete(
        self,
        prompt: str,
        *,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        timeout: int = 10,
        **kwargs
    ) -> str:
        response = self.client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout=timeout,
            messages=[{"role": "user", "content": prompt}],
            **kwargs
        )
        return response.content[0].text

    async def acomplete(self, prompt: str, **kwargs) -> str:
        # 异步实现类似...
        pass

    def structured_output(
        self,
        prompt: str,
        schema: dict,
        **kwargs
    ) -> dict:
        """使用 Claude 的 JSON mode"""
        response = self.client.messages.create(
            model=self._model,
            max_tokens=kwargs.get("max_tokens", 1024),
            timeout=kwargs.get("timeout", 10),
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object", "schema": schema},
        )
        import json
        return json.loads(response.content[0].text)

    @property
    def name(self) -> str:
        return self._model

    def count_tokens(self, text: str) -> int:
        return self.client.count_tokens(text)
```

---

## 四、模型路由（Router）

```python
# llm/router.py

from enum import Enum
from dataclasses import dataclass
from typing import Optional

class TaskType(Enum):
    CONTENT_UNDERSTANDING = "content_understanding"
    INTENT_GUESS = "intent_guess"
    CONTEXT_HYPOTHESIS = "context_hypothesis"
    RELATION_EXTRACTION = "relation_extraction"
    ACTION_SUGGESTION = "action_suggestion"
    RECALL_QUERY = "recall_query"  # V2

@dataclass
class ModelConfig:
    name: str
    provider: str  # "anthropic" / "openai"
    cost_per_1k_input: float
    cost_per_1k_output: float
    max_tokens: int
    strengths: list[str]  # ["reasoning", "extraction", "creative"]

class ModelRouter:
    """根据任务类型智能选择模型"""

    def __init__(self, clients: dict[str, LLMClient]):
        self.clients = clients
        self._model_configs = {
            # 高质量模型 — 用于核心推理任务
            "claude-sonnet-4-20250514": ModelConfig(
                name="claude-sonnet-4-20250514",
                provider="anthropic",
                cost_per_1k_input=0.003,
                cost_per_1k_output=0.015,
                max_tokens=4096,
                strengths=["reasoning", "intent", "context"]
            ),
            # 轻量模型 — 用于简单提取任务
            "claude-haiku-4-20250514": ModelConfig(
                name="claude-haiku-4-20250514",
                provider="anthropic",
                cost_per_1k_input=0.0008,
                cost_per_1k_output=0.004,
                max_tokens=4096,
                strengths=["extraction", "classification"]
            ),
        }

    def route(self, task_type: TaskType) -> LLMClient:
        """根据任务类型选择最适合的模型"""
        model_map = {
            TaskType.CONTENT_UNDERSTANDING: "claude-sonnet-4-20250514",
            TaskType.INTENT_GUESS: "claude-sonnet-4-20250514",  # 核心能力，用好模型
            TaskType.CONTEXT_HYPOTHESIS: "claude-sonnet-4-20250514",
            TaskType.RELATION_EXTRACTION: "claude-haiku-4-20250514",  # 轻量任务
            TaskType.ACTION_SUGGESTION: "claude-sonnet-4-20250514",
        }
        model_name = model_map.get(task_type, "claude-sonnet-4-20250514")
        return self.clients[model_name]

    def get_client(self, model_name: str) -> Optional[LLMClient]:
        return self.clients.get(model_name)
```

---

## 五、错误分类与处理

```python
# llm/error_classifier.py

from enum import Enum
from dataclasses import dataclass
from typing import Optional

class ErrorType(Enum):
    RATE_LIMIT = "rate_limit"           # 速率限制
    TIMEOUT = "timeout"                 # 超时
    AUTH_FAILURE = "auth_failure"       # 认证失败
    INVALID_REQUEST = "invalid_request" # 请求无效
    SERVER_ERROR = "server_error"       # 服务端错误
    UNKNOWN = "unknown"                 # 未知错误

@dataclass
class LLMError(Exception):
    error_type: ErrorType
    message: str
    is_retryable: bool
    original_exception: Optional[Exception] = None

class ErrorClassifier:
    """错误分类器 — 参考 hermes-agent"""

    def classify(self, exception: Exception) -> LLMError:
        """将异常分类为 LLMError"""
        error_str = str(exception).lower()

        if "rate limit" in error_str or "429" in error_str:
            return LLMError(
                error_type=ErrorType.RATE_LIMIT,
                message="API rate limit exceeded",
                is_retryable=True,
                original_exception=exception
            )
        elif "timeout" in error_str or "timed out" in error_str:
            return LLMError(
                error_type=ErrorType.TIMEOUT,
                message="Request timed out",
                is_retryable=True,
                original_exception=exception
            )
        elif "401" in error_str or "authentication" in error_str:
            return LLMError(
                error_type=ErrorType.AUTH_FAILURE,
                message="Authentication failed",
                is_retryable=False,
                original_exception=exception
            )
        elif "400" in error_str or "bad request" in error_str:
            return LLMError(
                error_type=ErrorType.INVALID_REQUEST,
                message="Invalid request",
                is_retryable=False,
                original_exception=exception
            )
        elif "500" in error_str or "502" in error_str or "503" in error_str:
            return LLMError(
                error_type=ErrorType.SERVER_ERROR,
                message="Server error",
                is_retryable=True,
                original_exception=exception
            )
        else:
            return LLMError(
                error_type=ErrorType.UNKNOWN,
                message=str(exception),
                is_retryable=True,
                original_exception=exception
            )
```

---

## 六、重试机制（Retry Handler）

```python
# llm/retry_handler.py

import time
import logging
from typing import TypeVar, Callable
from functools import wraps

from .error_classifier import LLMError, ErrorClassifier

T = TypeVar('T')

logger = logging.getLogger(__name__)

class RetryHandler:
    """指数退避重试 — 参考 hermes-agent"""

    def __init__(
        self,
        max_retries: int = 2,
        base_delay: float = 1.0,
        max_delay: float = 10.0,
        exponential_base: float = 2.0,
    ):
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.exponential_base = exponential_base
        self.error_classifier = ErrorClassifier()

    def execute(
        self,
        func: Callable[[], T],
        task_name: str = "LLM call"
    ) -> T:
        """执行带重试的函数"""
        last_error = None

        for attempt in range(self.max_retries + 1):
            try:
                return func()
            except Exception as e:
                last_error = e
                llm_error = self.error_classifier.classify(e)

                if not llm_error.is_retryable:
                    logger.error(f"[{task_name}] Non-retryable error: {llm_error}")
                    raise

                if attempt < self.max_retries:
                    delay = min(
                        self.base_delay * (self.exponential_base ** attempt),
                        self.max_delay
                    )
                    logger.warning(
                        f"[{task_name}] Attempt {attempt + 1} failed: {llm_error}. "
                        f"Retrying in {delay:.1f}s..."
                    )
                    time.sleep(delay)
                else:
                    logger.error(f"[{task_name}] All retries exhausted")

        raise last_error

    def with_retry(self, task_name: str = "LLM call"):
        """装饰器用法"""
        def decorator(func: Callable[..., T]) -> Callable[..., T]:
            @wraps(func)
            def wrapper(*args, **kwargs) -> T:
                return self.execute(
                    lambda: func(*args, **kwargs),
                    task_name=task_name
                )
            return wrapper
        return decorator
```

---

## 七、速率限制追踪

```python
# llm/rate_limiter.py

import time
import threading
from collections import deque
from dataclasses import dataclass, field

@dataclass
class RateLimitConfig:
    requests_per_minute: int = 60
    requests_per_day: int = 100000
    tokens_per_minute: int = 100000

class RateLimitTracker:
    """速率限制追踪 — 参考 hermes-agent"""

    def __init__(self, config: RateLimitConfig):
        self.config = config
        self._lock = threading.Lock()
        self._request_times: deque[float] = deque()
        self._token_counts: deque[tuple[float, int]] = deque()

    def track_request(self, token_count: int = 0):
        """记录一次请求"""
        now = time.time()
        with self._lock:
            self._request_times.append(now)
            if token_count > 0:
                self._token_counts.append((now, token_count))
            self._cleanup(now)

    def _cleanup(self, now: float):
        """清理过期的记录"""
        # 保留最近 1 分钟的请求
        while self._request_times and self._request_times[0] < now - 60:
            self._request_times.popleft()
        # 保留最近 1 分钟的 token 计数
        while self._token_counts and self._token_counts[0][0] < now - 60:
            self._token_counts.popleft()

    def check_limit(self, token_count: int = 0) -> tuple[bool, float]:
        """
        检查是否达到限制

        Returns:
            (is_allowed, wait_seconds)
        """
        now = time.time()
        with self._lock:
            self._cleanup(now)

            # 检查请求频率
            recent_requests = len(self._request_times)
            if recent_requests >= self.config.requests_per_minute:
                oldest = self._request_times[0]
                wait = 60 - (now - oldest)
                return False, max(0, wait)

            # 检查 token 频率
            if token_count > 0:
                recent_tokens = sum(t for _, t in self._token_counts)
                if recent_tokens + token_count > self.config.tokens_per_minute:
                    oldest_time = self._token_counts[0][0] if self._token_counts else now
                    wait = 60 - (now - oldest_time)
                    return False, max(0, wait)

            return True, 0

    def wait_if_needed(self, token_count: int = 0):
        """如果达到限制则等待"""
        is_allowed, wait_seconds = self.check_limit(token_count)
        if not is_allowed:
            time.sleep(wait_seconds)
```

---

## 八、Prompt 模板管理

```python
# llm/prompts/__init__.py

from .system import SYSTEM_PROMPT
from .tasks.content_understanding import CONTENT_UNDERSTANDING_PROMPT
from .tasks.intent_guess import INTENT_GUESS_PROMPT
from .tasks.context_hypothesis import CONTEXT_HYPOTHESIS_PROMPT
from .tasks.relation_extraction import RELATION_EXTRACTION_PROMPT
from .tasks.action_suggestion import ACTION_SUGGESTION_PROMPT

__all__ = [
    "SYSTEM_PROMPT",
    "CONTENT_UNDERSTANDING_PROMPT",
    "INTENT_GUESS_PROMPT",
    "CONTEXT_HYPOTHESIS_PROMPT",
    "RELATION_EXTRACTION_PROMPT",
    "ACTION_SUGGESTION_PROMPT",
]
```

```python
# llm/prompts/system.py

SYSTEM_PROMPT = """你是一个认知流助手，专注于补全用户"为什么记这条"。

硬约束：
- 不允许编造上下文
- 不允许泛总结（长摘要）
- 不允许信息扩写
- 不确定的用"你可能是因为……"

输出风格：
- 简洁，每个字段 ≤ 50 字
- 像助理对话，不像机器输出
- 具体，不泛泛而谈
"""
```

```python
# llm/prompts/tasks/intent_guess.py

INTENT_GUESS_PROMPT = """根据以下内容，推测用户为什么记这条。

原文：{text}
链接：{link}

可能的意图类型：
- 学习新技术
- 保存项目参考
- 记录灵感
- 跟踪进度
- 其他（请说明）

输出 JSON：
{{
    "intent_type": "主要类型",
    "why_saved": "1-2句话描述用户为什么记这条",
    "confidence": 0.0-1.0
}}

关键：重点是理解"为什么"，而不是总结"是什么"。"
"""
```

---

## 九、统一调用入口

```python
# llm/client.py（整合所有组件）

from typing import Optional
import logging

from .anthropic_client import AnthropicClient
from .router import ModelRouter, TaskType
from .retry_handler import RetryHandler
from .rate_limiter import RateLimitTracker, RateLimitConfig
from .error_classifier import ErrorClassifier, LLMError
from .prompts import (
    SYSTEM_PROMPT,
    CONTENT_UNDERSTANDING_PROMPT,
    INTENT_GUESS_PROMPT,
    CONTEXT_HYPOTHESIS_PROMPT,
    RELATION_EXTRACTION_PROMPT,
    ACTION_SUGGESTION_PROMPT,
)

logger = logging.getLogger(__name__)

class LLMService:
    """统一的 LLM 服务入口"""

    def __init__(self, api_key: str):
        # 初始化客户端
        anthropic_client = AnthropicClient(api_key=api_key)

        # 初始化路由
        self.router = ModelRouter(clients={
            "claude-sonnet-4-20250514": anthropic_client,
            "claude-haiku-4-20250514": anthropic_client,  # MVP 暂用同一 client
        })

        # 初始化重试处理器
        self.retry_handler = RetryHandler(max_retries=2)

        # 初始化速率限制
        self.rate_limiter = RateLimitTracker(RateLimitConfig())

    def content_understanding(
        self,
        text: str,
        link: Optional[str] = None
    ) -> dict:
        """内容理解"""
        prompt = CONTENT_UNDERSTANDING_PROMPT.format(text=text, link=link or "无")
        return self._call_structured(
            prompt=prompt,
            task_type=TaskType.CONTENT_UNDERSTANDING,
            schema={...}
        )

    def intent_guess(
        self,
        text: str,
        link: Optional[str] = None
    ) -> dict:
        """意图推测 — 核心能力"""
        prompt = INTENT_GUESS_PROMPT.format(text=text, link=link or "无")
        return self._call_structured(
            prompt=prompt,
            task_type=TaskType.INTENT_GUESS,
            schema={"intent_type": str, "why_saved": str, "confidence": float}
        )

    def _call_structured(
        self,
        prompt: str,
        task_type: TaskType,
        schema: dict
    ) -> dict:
        """带重试和限流的结构化调用"""
        client = self.router.route(task_type)

        def call():
            self.rate_limiter.wait_if_needed()
            return client.structured_output(
                prompt=prompt,
                schema=schema
            )

        try:
            return self.retry_handler.execute(call, task_name=task_type.value)
        except LLMError as e:
            logger.error(f"LLM call failed: {e}")
            raise
```

---

## 十、使用示例

```python
# 使用示例

from llm.client import LLMService

# 初始化
llm = LLMService(api_key="sk-...")

# 5 步 Pipeline 调用
step1 = llm.content_understanding(text="刚看到一个很棒的 agent skill 设计", link="...")
step2 = llm.intent_guess(text="刚看到一个很棒的 agent skill 设计", link="...")
step3 = llm.context_hypothesis(
    content=step1["content"],
    intent=step2["why_saved"],
    link="..."
)
step4 = llm.relation_extraction(content=step1["content"], intent=step2["intent_type"])
step5 = llm.action_suggestion(content=step1["content"], intent=step2["intent_type"])

# 组装最终输出
result = {
    "summary": step1["summary"],
    "intent": step2["why_saved"],
    "context_hypothesis": step3["context"],
    "related_topics": step4["topics"],
    "action_suggestions": step5["actions"],
    "confidence": min(step2["confidence"], step3["confidence"])
}
```
