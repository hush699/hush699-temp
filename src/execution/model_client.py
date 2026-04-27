"""Model client interfaces and an OpenAI-compatible HTTP implementation."""

from __future__ import annotations

import json
import socket
import time
from abc import ABC, abstractmethod
from urllib import error, request

from src.execution.logging_utils import get_logger, log_kv
from src.schemas.model import (
    ImageContentPart,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextContentPart,
)


class ModelClient(ABC):
    """Abstract interface for model-backed text generation."""

    @abstractmethod
    def generate(self, model_request: ModelRequest) -> ModelResponse:
        """Execute a model request and return normalized text output."""


class OpenAICompatibleModelClient(ModelClient):
    """HTTP client for OpenAI-compatible chat completion APIs."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        timeout_seconds: int = 60,
        default_headers: dict[str, str] | None = None,
        max_retries: int = 3,
        retry_backoff_seconds: float = 2.0,
    ) -> None:
        """Initialize the model client with provider connection settings."""
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.default_headers = default_headers or {}
        self.max_retries = max(0, max_retries)
        self.retry_backoff_seconds = max(0.0, retry_backoff_seconds)
        self.logger = get_logger(__name__)

    def generate(self, model_request: ModelRequest) -> ModelResponse:
        """Call a chat completion endpoint and normalize the first response choice."""
        payload = {
            "model": model_request.model_name,
            "messages": [
                {
                    "role": message.role,
                    "content": self._serialize_message_content(message),
                }
                for message in model_request.messages
            ],
            "temperature": model_request.temperature,
            "response_format": {"type": model_request.response_format},
        }
        endpoint = f"{self.base_url}/chat/completions"
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            **self.default_headers,
        }
        http_request = request.Request(
            endpoint,
            data=body,
            headers=headers,
            method="POST",
        )

        raw_response = self._send_with_retries(http_request, model_request.model_name, endpoint)

        parsed_response = json.loads(raw_response)
        try:
            content = parsed_response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(
                "Model API response did not contain choices[0].message.content"
            ) from exc

        log_kv(
            self.logger,
            "model_api_completed",
            model_name=model_request.model_name,
            endpoint=endpoint,
        )
        return ModelResponse(
            model_name=model_request.model_name,
            content=content,
            raw_response=raw_response,
        )

    def _send_with_retries(
        self,
        http_request: request.Request,
        model_name: str,
        endpoint: str,
    ) -> str:
        """Send an HTTP request with bounded retries for transient provider failures."""
        last_error: Exception | None = None
        for attempt_index in range(1, self.max_retries + 2):
            try:
                with request.urlopen(http_request, timeout=self.timeout_seconds) as response:
                    return response.read().decode("utf-8")
            except error.HTTPError as exc:
                error_body = exc.read().decode("utf-8", errors="replace")
                if exc.code not in {408, 409, 425, 429, 500, 502, 503, 504}:
                    raise RuntimeError(
                        f"Model API request failed with status {exc.code}: {error_body}"
                    ) from exc
                last_error = RuntimeError(
                    f"Model API request failed with status {exc.code}: {error_body}"
                )
            except error.URLError as exc:
                last_error = RuntimeError(f"Model API connection failed: {exc.reason}")
            except (ConnectionResetError, TimeoutError, socket.timeout) as exc:
                last_error = RuntimeError(f"Model API connection failed: {exc}")

            if attempt_index > self.max_retries:
                break
            sleep_seconds = self.retry_backoff_seconds * attempt_index
            log_kv(
                self.logger,
                "model_api_retrying",
                model_name=model_name,
                endpoint=endpoint,
                attempt_index=attempt_index,
                max_retries=self.max_retries,
                sleep_seconds=sleep_seconds,
                reason=str(last_error),
            )
            if sleep_seconds:
                time.sleep(sleep_seconds)

        assert last_error is not None
        raise last_error

    def _serialize_message_content(
        self,
        message: ModelMessage,
    ) -> str | list[dict[str, str | dict[str, str]]]:
        """Serialize text-only or multimodal message content for the provider."""
        if isinstance(message.content, str):
            return message.content

        serialized_parts: list[dict[str, str | dict[str, str]]] = []
        for part in message.content:
            if isinstance(part, TextContentPart):
                serialized_parts.append(
                    {
                        "type": part.type,
                        "text": part.text,
                    }
                )
            elif isinstance(part, ImageContentPart):
                serialized_parts.append(
                    {
                        "type": part.type,
                        "image_url": {"url": part.image_url},
                    }
                )
            else:
                raise TypeError(f"Unsupported content part: {type(part)!r}")

        return serialized_parts
