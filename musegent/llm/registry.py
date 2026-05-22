"""Provider metadata registry for MuseGent."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderSpec:
    """Declarative metadata for a supported LLM provider."""

    key: str
    title: str
    description: str
    api_key_env: str | None
    example_model: str
    supports_base_url: bool = True
    requires_base_url: bool = False
    requires_api_key: bool = True
    default_base_url: str | None = None


class ProviderRegistry:
    """Central registry for provider metadata and validation."""

    def __init__(self) -> None:
        self._providers = {
            "anthropic": ProviderSpec(
                key="anthropic",
                title="Claude",
                description="Anthropic Claude models.",
                api_key_env="ANTHROPIC_API_KEY",
                example_model="claude-sonnet-4-20250514",
                default_base_url="https://api.anthropic.com",
            ),
            "openai": ProviderSpec(
                key="openai",
                title="GPT",
                description="OpenAI GPT models.",
                api_key_env="OPENAI_API_KEY",
                example_model="gpt-4.1-mini",
                default_base_url="https://api.openai.com/v1",
            ),
            "qwen": ProviderSpec(
                key="qwen",
                title="Qwen",
                description="Alibaba Qwen models.",
                api_key_env="QWEN_API_KEY",
                example_model="qwen-max",
                default_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            ),
            "minimax": ProviderSpec(
                key="minimax",
                title="MiniMax",
                description="MiniMax models.",
                api_key_env="MINIMAX_API_KEY",
                example_model="MiniMax-M1",
                default_base_url="https://api.minimaxi.com/v1",
            ),
            "glm": ProviderSpec(
                key="glm",
                title="GLM",
                description="Zhipu GLM models.",
                api_key_env="GLM_API_KEY",
                example_model="glm-4.5-air",
                default_base_url="https://open.bigmodel.cn/api/paas/v4",
            ),
            "local": ProviderSpec(
                key="local",
                title="Local",
                description="Local OpenAI-compatible servers such as Ollama or LM Studio.",
                api_key_env="LOCAL_LLM_API_KEY",
                example_model="qwen2.5:14b-instruct",
                requires_base_url=True,
                requires_api_key=False,
                default_base_url="http://127.0.0.1:11434/v1",
            ),
        }

    def list(self) -> list[ProviderSpec]:
        """Return all supported providers in a stable order."""
        return list(self._providers.values())

    def get(self, key: str) -> ProviderSpec:
        """Return metadata for a provider key."""
        try:
            return self._providers[key]
        except KeyError as exc:
            choices = ", ".join(sorted(self._providers))
            raise ValueError(f"Unsupported provider `{key}`. Expected one of: {choices}") from exc

    def keys(self) -> list[str]:
        """Return supported provider keys."""
        return list(self._providers)


provider_registry = ProviderRegistry()
