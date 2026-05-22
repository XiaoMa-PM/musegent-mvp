"""Anthropic provider client."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from musegent.llm.client import LLMClient
from musegent.llm.exceptions import ErrorType, LLMError, http_error_type
from musegent.llm.parsing import parse_json_response_text


class AnthropicClient(LLMClient):
    """HTTP client for Anthropic's Messages API."""

    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        base_url: str,
        timeout: int = 30,
        anthropic_version: str = "2023-06-01",
    ) -> None:
        self._model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.anthropic_version = anthropic_version

    @property
    def name(self) -> str:
        """Return the configured model name."""
        return self._model

    def complete(
        self,
        prompt: str,
        *,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        timeout: int = 10,
        **kwargs: Any,
    ) -> str:
        payload = self._build_payload(
            prompt=prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            system_prompt=kwargs.get("system_prompt"),
        )
        response = self._post_json(payload, timeout=timeout)
        return self._extract_text(response)

    async def acomplete(
        self,
        prompt: str,
        *,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        timeout: int = 10,
        **kwargs: Any,
    ) -> str:
        """Generate plain-text output asynchronously."""
        return await asyncio.to_thread(
            self.complete,
            prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout=timeout,
            **kwargs,
        )

    def structured_output(
        self,
        prompt: str,
        schema: dict[str, Any],
        *,
        max_tokens: int = 1024,
        timeout: int = 10,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Generate JSON-shaped output and validate required keys."""
        response_text = self.complete(
            prompt,
            max_tokens=max_tokens,
            temperature=0.0,
            timeout=timeout,
            **kwargs,
        )
        parsed = parse_json_response_text(response_text)
        missing = [key for key in schema if key not in parsed]
        if missing:
            raise LLMError(
                ErrorType.STRUCTURED_OUTPUT,
                f"Missing expected keys: {', '.join(missing)}",
                retryable=True,
            )
        return parsed

    def _build_payload(
        self,
        *,
        prompt: str,
        max_tokens: int,
        temperature: float,
        system_prompt: str | None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self._model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system_prompt:
            payload["system"] = system_prompt
        return payload

    def _post_json(self, payload: dict[str, Any], *, timeout: int) -> dict[str, Any]:
        request = Request(
            url=f"{self.base_url}/v1/messages",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": self.anthropic_version,
                "Content-Type": "application/json; charset=utf-8",
            },
            method="POST",
        )

        try:
            with urlopen(request, timeout=timeout or self.timeout) as response:
                body = response.read().decode("utf-8")
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise LLMError(
                error_type=http_error_type(exc.code),
                message=f"HTTP {exc.code}: {detail}",
                retryable=exc.code >= 500 or exc.code == 429,
            ) from exc
        except URLError as exc:
            raise LLMError(ErrorType.NETWORK, str(exc), retryable=True) from exc

        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise LLMError(
                ErrorType.STRUCTURED_OUTPUT,
                f"Provider returned non-JSON response: {body[:200]}",
                retryable=True,
            ) from exc

    def _extract_text(self, response: dict[str, Any]) -> str:
        try:
            blocks = response["content"]
            text_blocks = [block["text"] for block in blocks if block.get("type") == "text"]
        except (KeyError, TypeError) as exc:
            raise LLMError(
                ErrorType.STRUCTURED_OUTPUT,
                f"Unexpected response shape: {response}",
                retryable=True,
            ) from exc

        if not text_blocks:
            raise LLMError(
                ErrorType.STRUCTURED_OUTPUT,
                f"No text content returned: {response}",
                retryable=True,
            )
        return "\n".join(text_blocks)
