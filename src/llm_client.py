"""OpenAI-compatible LM Studio client, serialized and loopback-only by default."""

import logging
import threading
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)


class LLMClientError(Exception):
    """Raised for connection, timeout, HTTP, or malformed-model failures."""


class LLMClient:
    """Talk to the existing LM Studio server without launching any model."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:1234/v1",
        model_id: str = "nvidia/nemotron-3-nano-4b",
        timeout_seconds: float = 120.0,
        max_tokens: int = 768,
        temperature: float = 0.2,
        enforce_loopback: bool = True,
    ):
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.timeout_seconds = timeout_seconds
        self.max_tokens = max_tokens
        self.temperature = temperature
        self._semaphore = threading.Semaphore(1)

        if enforce_loopback:
            host = urlparse(self.base_url).hostname or ""
            if host not in {"127.0.0.1", "localhost", "::1"}:
                raise ValueError("Local-only policy: LM Studio base URL must be loopback")

    def health_check(self) -> dict[str, Any]:
        try:
            response = httpx.get(f"{self.base_url}/models", timeout=5.0)
            response.raise_for_status()
            models = [m.get("id") for m in response.json().get("data", [])]
            return {
                "connected": True,
                "available_models": models,
                "configured_model": self.model_id,
                "model_loaded": self.model_id in models,
            }
        except Exception as exc:
            return {
                "connected": False,
                "configured_model": self.model_id,
                "error": f"{type(exc).__name__}: {exc}",
            }

    def discover_model_id(self) -> str:
        try:
            response = httpx.get(f"{self.base_url}/models", timeout=5.0)
            response.raise_for_status()
            models = [m.get("id") for m in response.json().get("data", [])]
            if self.model_id in models:
                return self.model_id
            if models:
                logger.warning("Configured model %s not served; using %s", self.model_id, models[0])
                return str(models[0])
        except Exception as exc:
            logger.warning("Model discovery failed: %s", type(exc).__name__)
        return self.model_id

    def complete(self, messages: list[dict[str, str]]) -> str:
        payload = {
            "model": self.discover_model_id(),
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": False,
        }
        with self._semaphore:
            try:
                response = httpx.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    timeout=self.timeout_seconds,
                )
            except httpx.TimeoutException as exc:
                raise LLMClientError("LM Studio request timed out") from exc
            except httpx.RequestError as exc:
                raise LLMClientError(f"LM Studio unavailable: {type(exc).__name__}") from exc

        if response.status_code != 200:
            raise LLMClientError(f"LM Studio returned HTTP {response.status_code}")
        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMClientError("LM Studio returned a malformed response") from exc
        if not isinstance(content, str) or not content.strip():
            raise LLMClientError("LM Studio returned an empty response")
        return content.strip()
