"""OpenAI-compatible client for LM Studio."""

import logging
from typing import List, Optional, Dict, Any

import httpx

logger = logging.getLogger(__name__)


class LLMClient:
    """OpenAI-compatible HTTP client for LM Studio."""

    def __init__(self, base_url: str = "http://127.0.0.1:1234/v1", model_id: Optional[str] = None):
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self._client = httpx.Client(base_url=self.base_url, timeout=30.0)

    def _discover_model(self) -> Optional[str]:
        """Discover the current model ID from LM Studio's /models endpoint."""
        if self.model_id:
            return self.model_id

        try:
            response = self._client.get("/models", timeout=10.0)
            models = response.json().get("data", [])
            for m in models:
                mid = m.get("id")
                if mid and mid.startswith(self.model_id or ""):
                    return mid
        except Exception as e:
            logger.warning(f"Could not discover model: {e}")

        # Default to known model ID if discovery fails
        return "prism-ml/bonsai-27b"

    def get_completion(
        self,
        messages: List[Dict[str, str]],
        model_id: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 512,
    ) -> Dict[str, Any]:
        """Call the chat completions endpoint."""
        model = model_id or self.model_id or self._discover_model()

        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }

        try:
            response = self._client.post("/chat/completions", json=payload)
            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"LLM API error {response.status_code}: {response.text}")
                raise Exception(f"LM Studio API returned {response.status_code}")
        except httpx.RequestError as e:
            logger.error(f"LM Studio connection failed: {e}")
            raise

    def health_check(self) -> Dict[str, Any]:
        """Check connectivity and available models."""
        try:
            response = self._client.get("/models", timeout=5.0)
            return {
                "connected": True,
                "status_code": response.status_code,
                "available_models": [m.get("id") for m in response.json().get("data", [])],
            }
        except Exception as e:
            return {"connected": False, "error": str(e)}
