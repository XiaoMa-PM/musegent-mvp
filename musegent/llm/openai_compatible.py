"""OpenAI-compatible HTTP clients for supported providers."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from musegent.llm.client import LLMClient
from musegent.llm.exceptions import ErrorType, LLMError, http_error_type
from musegent.llm.parsing import parse_json_response_text


class OpenAICompatibleClient(LLMClient):
    """HTTP client for providers that implement OpenAI-style chat completions."""

    def __init__(
        self,
        *,
        provider: str,
        model: str,
        api_key: str | None,
        base_url: str,
        timeout: int = 30,
        extra_body: dict[str, Any] | None = None,
    ) -> None:
        self.provider = provider
        self._model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.extra_body = extra_body or {}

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
        """Generate plain-text output from a provider."""
        payload = self._build_payload(
            prompt=prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            system_prompt=kwargs.get("system_prompt"),
            response_format=kwargs.get("response_format"),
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
            response_format={"type": "json_object"},
            **kwargs,
        )
        parsed = self._parse_json_content(response_text)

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
        response_format: dict[str, Any] | None,
    ) -> dict[str, Any]:
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format is not None:
            payload["response_format"] = response_format
        payload.update(self.extra_body)
        return payload

    def _post_json(self, payload: dict[str, Any], *, timeout: int) -> dict[str, Any]:
        url = f"{self.base_url}/chat/completions"
        request = Request(
            url=url,
            data=json.dumps(payload).encode("utf-8"),
            headers=self._build_headers(),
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
            content = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(
                ErrorType.STRUCTURED_OUTPUT,
                f"Unexpected response shape: {response}",
                retryable=True,
            ) from exc
        return str(content)

    def _parse_json_content(self, text: str) -> dict[str, Any]:
        return parse_json_response_text(text)

    def _build_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers
