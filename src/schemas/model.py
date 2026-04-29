"""Schemas for model-backed execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass(slots=True)
class TextContentPart:
    """Text content included in a multimodal model message."""

    text: str
    type: str = "text"


@dataclass(slots=True)
class ImageContentPart:
    """Image content included in a multimodal model message."""

    image_url: str
    type: str = "image_url"


@dataclass(slots=True)
class ModelMessage:
    """A single structured chat message sent to a model."""

    role: str
    content: str | List[TextContentPart | ImageContentPart]


@dataclass(slots=True)
class ModelRequest:
    """Structured request used by model clients."""

    model_name: str
    messages: List[ModelMessage]
    temperature: float = 0.0
    response_format: str = "json_object"


@dataclass(slots=True)
class ModelResponse:
    """Normalized response returned from a model client."""

    model_name: str
    content: str
    raw_response: str = ""


@dataclass(slots=True)
class CodeGeneratorConfig:
    """Runtime configuration for the code generator's model client."""

    provider: str
    model_name: str
    api_key: str
    base_url: str
    timeout_seconds: int = 60
    temperature: float = 0.0
    default_headers: dict[str, str] = field(default_factory=dict)
    max_retries: int = 3
    retry_backoff_seconds: float = 2.0
