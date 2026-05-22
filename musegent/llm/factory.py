"""Factory helpers to construct provider clients from MuseGent settings."""

from __future__ import annotations

from musegent.config import Config, config
from musegent.llm.anthropic_client import AnthropicClient
from musegent.llm.client import LLMClient
from musegent.llm.exceptions import ErrorType, LLMError
from musegent.llm.glm_client import GLMClient
from musegent.llm.local_client import LocalClient
from musegent.llm.minimax_client import MiniMaxClient
from musegent.llm.openai_client import OpenAIClient
from musegent.llm.qwen_client import QwenClient
from musegent.llm.settings import ResolvedModelSelection


def build_client(selection: ResolvedModelSelection, runtime_config: Config = config) -> LLMClient:
    """Construct a concrete provider client from a resolved selection."""
    provider = selection.provider

    if provider == "anthropic":
        api_key = runtime_config.anthropic_api_key
        if not api_key:
            raise LLMError(ErrorType.AUTH_FAILURE, "Missing ANTHROPIC_API_KEY", retryable=False)
        return AnthropicClient(
            model=selection.model,
            api_key=api_key,
            base_url=selection.base_url or "https://api.anthropic.com",
            timeout=runtime_config.llm_timeout,
        )

    if provider == "openai":
        api_key = runtime_config.openai_api_key
        if not api_key:
            raise LLMError(ErrorType.AUTH_FAILURE, "Missing OPENAI_API_KEY", retryable=False)
        return OpenAIClient(
            model=selection.model,
            api_key=api_key,
            base_url=selection.base_url or "https://api.openai.com/v1",
            timeout=runtime_config.llm_timeout,
        )

    if provider == "qwen":
        api_key = runtime_config.qwen_api_key
        if not api_key:
            raise LLMError(ErrorType.AUTH_FAILURE, "Missing QWEN_API_KEY", retryable=False)
        return QwenClient(
            model=selection.model,
            api_key=api_key,
            base_url=selection.base_url or "https://dashscope.aliyuncs.com/compatible-mode/v1",
            timeout=runtime_config.llm_timeout,
        )

    if provider == "minimax":
        api_key = runtime_config.minimax_api_key
        if not api_key:
            raise LLMError(ErrorType.AUTH_FAILURE, "Missing MINIMAX_API_KEY", retryable=False)
        return MiniMaxClient(
            model=selection.model,
            api_key=api_key,
            base_url=selection.base_url or "https://api.minimaxi.com/v1",
            timeout=runtime_config.llm_timeout,
        )

    if provider == "glm":
        api_key = runtime_config.glm_api_key
        if not api_key:
            raise LLMError(ErrorType.AUTH_FAILURE, "Missing GLM_API_KEY", retryable=False)
        return GLMClient(
            model=selection.model,
            api_key=api_key,
            base_url=selection.base_url or "https://open.bigmodel.cn/api/paas/v4",
            timeout=runtime_config.llm_timeout,
        )

    if provider == "local":
        return LocalClient(
            model=selection.model,
            api_key=runtime_config.local_llm_api_key,
            base_url=selection.base_url or runtime_config.local_llm_base_url or "http://127.0.0.1:11434/v1",
            timeout=runtime_config.llm_timeout,
        )

    raise LLMError(
        ErrorType.INVALID_REQUEST,
        f"Provider `{provider}` is not implemented yet in runtime clients.",
        retryable=False,
    )
