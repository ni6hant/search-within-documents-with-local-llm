"""Local LLM provider discovery and switching for LM Studio and Ollama."""

import logging
import threading
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

PROVIDER_DEFAULTS = {
    "lm_studio": "http://127.0.0.1:1234/v1",
    "ollama": "http://127.0.0.1:11434/v1",
}


class LLMClientError(Exception):
    """Raised for connection, timeout, HTTP, or malformed-model failures."""


def _loopback(host: str) -> bool:
    return host in {"127.0.0.1", "localhost", "::1"}


class LLMClient:
    """Talk to LM Studio or Ollama; supports mid-chat model switching."""

    def __init__(
        self,
        provider: str = "lm_studio",
        model_id: str = "nvidia/nemotron-3-nano-4b",
        base_url: str | None = None,
        timeout_seconds: float = 120.0,
        max_tokens: int = 768,
        temperature: float = 0.2,
        enforce_loopback: bool = True,
    ):
        self.provider = provider
        self.model_id = model_id
        self.base_url = (base_url or PROVIDER_DEFAULTS.get(provider, PROVIDER_DEFAULTS["lm_studio"])).rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_tokens = max_tokens
        self.temperature = temperature
        self._lock = threading.RLock()
        self._semaphore = threading.Semaphore(1)

        if enforce_loopback:
            host = urlparse(self.base_url).hostname or ""
            if not _loopback(host):
                raise ValueError("Local-only policy: LLM base URL must be loopback")

    def set_active(self, provider: str, model_id: str, base_url: str | None = None) -> None:
        with self._lock:
            self.provider = provider
            self.model_id = model_id
            self.base_url = (base_url or PROVIDER_DEFAULTS.get(provider, self.base_url)).rstrip("/")

    def active(self) -> dict[str, str]:
        with self._lock:
            return {"provider": self.provider, "model": self.model_id, "base_url": self.base_url}

    @staticmethod
    def detect_providers() -> list[dict[str, Any]]:
        results = []
        for provider, base_url in PROVIDER_DEFAULTS.items():
            try:
                response = httpx.get(f"{base_url}/models", timeout=3.0)
                response.raise_for_status()
                models = [m.get("id") for m in response.json().get("data", []) if m.get("id")]
                results.append({
                    "provider": provider,
                    "base_url": base_url,
                    "connected": True,
                    "models": models,
                })
            except Exception as exc:
                results.append({
                    "provider": provider,
                    "base_url": base_url,
                    "connected": False,
                    "models": [],
                    "error": f"{type(exc).__name__}: {exc}",
                })
        # Ollama native endpoint for completeness
        try:
            response = httpx.get("http://127.0.0.1:11434/api/tags", timeout=3.0)
            response.raise_for_status()
            native = [m.get("name") for m in response.json().get("models", []) if m.get("name")]
            # merge into ollama entry
            for entry in results:
                if entry["provider"] == "ollama":
                    entry["native_models"] = native
        except Exception:
            pass
        return results

    def health_check(self) -> dict[str, Any]:
        with self._lock:
            base_url = self.base_url
            model_id = self.model_id
            provider = self.provider
        try:
            response = httpx.get(f"{base_url}/models", timeout=5.0)
            response.raise_for_status()
            models = [m.get("id") for m in response.json().get("data", [])]
            return {
                "connected": True,
                "provider": provider,
                "configured_model": model_id,
                "available_models": models,
                "model_loaded": model_id in models,
            }
        except Exception as exc:
            return {
                "connected": False,
                "provider": provider,
                "configured_model": model_id,
                "error": "LM Studio is not running or no model is loaded. Start LM Studio, load a model, then retry.",
            }

    def discover_model_id(self) -> str:
        with self._lock:
            base_url = self.base_url
            model_id = self.model_id
        try:
            response = httpx.get(f"{base_url}/models", timeout=5.0)
            response.raise_for_status()
            models = [m.get("id") for m in response.json().get("data", [])]
            if model_id in models:
                return model_id
            if models:
                logger.warning("Configured model %s not served; using %s", model_id, models[0])
                return str(models[0])
        except Exception as exc:
            logger.warning("Model discovery failed: %s", type(exc).__name__)
        return model_id

    def complete(self, messages: list[dict[str, str]], cancel_event=None) -> str:
        with self._lock:
            base_url = self.base_url
            model_id = self.discover_model_id()
        payload = {
            "model": model_id,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": False,
        }

        result: dict[str, Any] = {"response": None, "error": None}

        def worker():
            try:
                response = httpx.post(
                    f"{base_url}/chat/completions",
                    json=payload,
                    timeout=self.timeout_seconds,
                )
                result["response"] = response
            except Exception as exc:  # noqa: BLE001
                result["error"] = exc

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        while thread.is_alive():
            if cancel_event is not None and cancel_event.is_set():
                raise LLMClientError("cancelled by user")
            thread.join(timeout=0.5)

        if cancel_event is not None and cancel_event.is_set():
            raise LLMClientError("cancelled by user")
        if result["error"] is not None:
            exc = result["error"]
            if isinstance(exc, httpx.TimeoutException):
                raise LLMClientError("LLM request timed out") from exc
            if isinstance(exc, httpx.RequestError):
                raise LLMClientError("LM Studio is not running or no model is loaded. Start LM Studio, load a model, then retry.") from exc
            raise LLMClientError(f"LLM error: {type(exc).__name__}") from exc
        response = result["response"]
        if response.status_code != 200:
            raise LLMClientError(f"LLM returned HTTP {response.status_code}")
        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMClientError("LLM returned a malformed response") from exc
        if not isinstance(content, str) or not content.strip():
            raise LLMClientError("LLM returned an empty response")
        return content.strip()
