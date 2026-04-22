"""Natural-language bbox tool using an OpenAI-compatible multimodal model."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
from typing import Any, Sequence

from PIL import Image, ImageDraw

from src.execution.logging_utils import get_logger, log_kv
from src.execution.model_client import ModelClient, OpenAICompatibleModelClient
from src.schemas.model import ImageContentPart, ModelMessage, ModelRequest, ModelResponse, TextContentPart


@dataclass(slots=True)
class NLBBoxResult:
    """Structured result from natural-language bbox prediction."""

    image_path: str
    query: str
    model_name: str
    bbox_xyxy_norm: list[float]
    bbox_xyxy_pixel: list[int]
    confidence: float | None
    reason: str
    overlay_path: str
    summary_json_path: str


class NLBBoxTool:
    """Predict one normalized bbox from text query plus image context."""

    def __init__(self, model_client: ModelClient | None = None) -> None:
        """Initialize tool logger and optional model client dependency."""
        self.logger = get_logger(__name__)
        self.model_client = model_client

    def run(
        self,
        image_path: str,
        query: str,
        output_dir: str,
        label: str = "nl_bbox",
        model_name: str = "gpt-4o-2024-11-20",
        temperature: float = 0.0,
        api_key: str | None = None,
        base_url: str | None = None,
        model_client: ModelClient | None = None,
    ) -> NLBBoxResult:
        """Run one multimodal request and persist bbox artifacts."""
        if not query.strip():
            raise ValueError("query must not be empty.")

        input_path = Path(image_path).resolve()
        if not input_path.exists():
            raise FileNotFoundError(f"Input image not found: {input_path}")

        output_dir_path = Path(output_dir).resolve()
        output_dir_path.mkdir(parents=True, exist_ok=True)

        client = model_client or self.model_client or self._build_default_client(
            api_key=api_key,
            base_url=base_url,
        )
        request_payload = ModelRequest(
            model_name=model_name,
            messages=self._build_messages(query=query, image_path=input_path),
            temperature=float(temperature),
        )
        response = client.generate(request_payload)
        bbox_payload = self._parse_bbox_payload(response)

        with Image.open(input_path).convert("RGB") as image:
            width, height = image.size
            bbox_norm = self._normalize_and_clamp_bbox(bbox_payload["bbox_xyxy_norm"])
            bbox_pixel = self._norm_to_pixel_bbox(bbox_norm, width=width, height=height)
            safe_label = self._sanitize_label(label)
            overlay_path = output_dir_path / f"{safe_label}_bbox_overlay.png"
            summary_json_path = output_dir_path / f"{safe_label}_bbox_result.json"
            self._save_overlay(
                image=image,
                bbox_xyxy_pixel=bbox_pixel,
                label_text=query,
                output_path=overlay_path,
            )

        confidence = None
        if "confidence" in bbox_payload and bbox_payload["confidence"] is not None:
            try:
                confidence = float(bbox_payload["confidence"])
            except (TypeError, ValueError) as exc:
                raise ValueError("confidence must be numeric when provided.") from exc
        reason = str(bbox_payload.get("reason", "")).strip()

        result = NLBBoxResult(
            image_path=str(input_path),
            query=query,
            model_name=model_name,
            bbox_xyxy_norm=bbox_norm,
            bbox_xyxy_pixel=bbox_pixel,
            confidence=confidence,
            reason=reason,
            overlay_path=str(overlay_path),
            summary_json_path=str(summary_json_path),
        )
        summary_json_path.write_text(
            json.dumps(
                {
                    "image_path": result.image_path,
                    "query": result.query,
                    "model_name": result.model_name,
                    "bbox_xyxy_norm": result.bbox_xyxy_norm,
                    "bbox_xyxy_pixel": result.bbox_xyxy_pixel,
                    "confidence": result.confidence,
                    "reason": result.reason,
                    "overlay_path": result.overlay_path,
                    "raw_response": response.raw_response,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        log_kv(
            self.logger,
            "nl_bbox_tool_completed",
            image_path=result.image_path,
            model_name=result.model_name,
            query=result.query,
            bbox_xyxy_norm=result.bbox_xyxy_norm,
            summary_json_path=result.summary_json_path,
        )
        return result

    def _build_default_client(
        self,
        api_key: str | None,
        base_url: str | None,
    ) -> OpenAICompatibleModelClient:
        """Build a default OpenAI-compatible model client from args/env."""
        resolved_api_key = (
            api_key
            or os.environ.get("NL_BBOX_API_KEY", "").strip()
            or os.environ.get("CHARTCRAFT_MODEL_API_KEY", "").strip()
        )
        resolved_base_url = (
            base_url
            or os.environ.get("NL_BBOX_BASE_URL", "").strip()
            or os.environ.get("CHARTCRAFT_MODEL_BASE_URL", "").strip()
            or "https://api.openai.com/v1"
        )
        if not resolved_api_key:
            raise ValueError(
                "Missing API key. Pass api_key or set NL_BBOX_API_KEY/CHARTCRAFT_MODEL_API_KEY."
            )
        return OpenAICompatibleModelClient(
            api_key=resolved_api_key,
            base_url=resolved_base_url,
            timeout_seconds=60,
        )

    def _build_messages(self, query: str, image_path: Path) -> list[ModelMessage]:
        """Build multimodal messages for bbox localization."""
        system_prompt = (
            "You are a bbox localization assistant.\n"
            "Return strictly one JSON object.\n"
            "Required field:\n"
            '{"bbox_xyxy_norm":[x0,y0,x1,y1]}\n'
            "Optional fields:\n"
            '{"confidence":0.0-1.0, "reason":"..."}\n'
            "Rules:\n"
            "- bbox coordinates must be normalized floats in [0,1].\n"
            "- Must satisfy x0 < x1 and y0 < y1.\n"
            "- Return exactly one bbox."
        )
        user_text = (
            "Locate the region matching this request and return JSON only.\n"
            f"Request: {query}"
        )
        image_data_url = self._to_png_data_url(image_path)
        return [
            ModelMessage(role="system", content=system_prompt),
            ModelMessage(
                role="user",
                content=[
                    TextContentPart(text=user_text),
                    ImageContentPart(image_url=image_data_url),
                ],
            ),
        ]

    def _to_png_data_url(self, image_path: Path) -> str:
        """Serialize an image as PNG data URL for multimodal requests."""
        with Image.open(image_path).convert("RGB") as image:
            from io import BytesIO

            buffer = BytesIO()
            image.save(buffer, format="PNG")
            encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
        return f"data:image/png;base64,{encoded}"

    def _parse_bbox_payload(self, response: ModelResponse) -> dict[str, Any]:
        """Parse and validate model response payload."""
        content = response.content.strip()
        cleaned = self._extract_json_string(content)
        payload = self._load_json_object(cleaned)
        bbox = payload.get("bbox_xyxy_norm")
        if not isinstance(bbox, list) or len(bbox) != 4:
            raise ValueError("Model response must include bbox_xyxy_norm with 4 numbers.")
        if not all(isinstance(value, (int, float)) for value in bbox):
            raise ValueError("bbox_xyxy_norm values must be numeric.")
        return payload

    def _extract_json_string(self, content: str) -> str:
        """Extract JSON payload from plain text or fenced markdown."""
        fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", content, flags=re.DOTALL | re.IGNORECASE)
        if fence_match:
            return fence_match.group(1).strip()
        return content

    def _load_json_object(self, text: str) -> dict[str, Any]:
        """Load a JSON object, allowing surrounding non-JSON text."""
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        first = text.find("{")
        last = text.rfind("}")
        if first == -1 or last == -1 or first >= last:
            raise ValueError("Model response was not valid JSON.")
        candidate = text[first : last + 1]
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError as exc:
            raise ValueError("Model response was not valid JSON.") from exc
        if not isinstance(parsed, dict):
            raise ValueError("Model response JSON must be an object.")
        return parsed

    def _normalize_and_clamp_bbox(self, bbox_xyxy_norm: Sequence[float]) -> list[float]:
        """Normalize bbox values into [0,1] and validate ordering."""
        x0, y0, x1, y1 = [float(value) for value in bbox_xyxy_norm]
        x0 = max(0.0, min(1.0, x0))
        y0 = max(0.0, min(1.0, y0))
        x1 = max(0.0, min(1.0, x1))
        y1 = max(0.0, min(1.0, y1))
        if x0 >= x1 or y0 >= y1:
            raise ValueError("bbox_xyxy_norm must satisfy x0 < x1 and y0 < y1 after clamp.")
        return [x0, y0, x1, y1]

    def _norm_to_pixel_bbox(
        self,
        bbox_xyxy_norm: Sequence[float],
        width: int,
        height: int,
    ) -> list[int]:
        """Convert normalized bbox into integer pixel bbox."""
        x0 = int(round(float(bbox_xyxy_norm[0]) * width))
        y0 = int(round(float(bbox_xyxy_norm[1]) * height))
        x1 = int(round(float(bbox_xyxy_norm[2]) * width))
        y1 = int(round(float(bbox_xyxy_norm[3]) * height))

        x0 = max(0, min(width - 1, x0))
        y0 = max(0, min(height - 1, y0))
        x1 = max(1, min(width, x1))
        y1 = max(1, min(height, y1))
        if x0 >= x1 or y0 >= y1:
            raise ValueError("bbox_xyxy_norm resolved to empty pixel bbox.")
        return [x0, y0, x1, y1]

    def _save_overlay(
        self,
        image: Image.Image,
        bbox_xyxy_pixel: Sequence[int],
        label_text: str,
        output_path: Path,
    ) -> None:
        """Render bbox overlay image for debugging."""
        overlay = image.copy().convert("RGB")
        draw = ImageDraw.Draw(overlay)
        x0, y0, x1, y1 = [int(value) for value in bbox_xyxy_pixel]
        draw.rectangle((x0, y0, x1, y1), outline=(255, 64, 64), width=3)
        draw.text((x0 + 2, max(0, y0 - 14)), label_text[:80], fill=(255, 64, 64))
        overlay.save(output_path)

    def _sanitize_label(self, label: str) -> str:
        """Create filesystem-safe label for artifact names."""
        sanitized = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in label)
        return sanitized or "nl_bbox"

