"""Model-assisted axis range confirmation tool."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from src.execution.config import (
    load_code_generator_config,
    load_execution_model_enabled,
    load_execution_model_name,
    load_execution_temperature,
)
from src.execution.logging_utils import get_logger, log_kv
from src.execution.model_client import OpenAICompatibleModelClient
from src.prompts.axis_confirm_prompt import AxisConfirmPromptBuilder
from src.schemas.model import ImageContentPart, ModelMessage, ModelRequest, TextContentPart


class AxisConfirmTool:
    """Confirm axis start/end range from guided axis visualization + numeric context."""

    def __init__(self) -> None:
        """Initialize tool runtime."""
        self.logger = get_logger(__name__)
        self.prompt_builder = AxisConfirmPromptBuilder()
        self.model_client: OpenAICompatibleModelClient | None = None
        self.model_name = ""
        self.temperature = 0.0
        self._model_runtime_initialized = False
        self._model_enabled = False

    def run(
        self,
        image_path: str,
        target_description: str,
        axis_payload: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Confirm final axis range from guided image and prior axis estimation payload."""
        axis = str(axis_payload.get("axis", "y")).strip() or "y"
        fallback_range = self._fallback_axis_range(axis_payload)
        fallback_min, fallback_max = fallback_range

        confirmed_min = fallback_min
        confirmed_max = fallback_max
        decision_mode = "fallback"
        notes = "model unavailable; used axis payload estimation fallback"

        if self._ensure_model_runtime() and self.model_client is not None:
            guided_path = str(axis_payload.get("axis_focus_guided_path", "")).strip()
            focus_path = str(axis_payload.get("axis_focus_path", "")).strip()
            candidate_image = guided_path or focus_path or image_path
            image_file = Path(candidate_image)
            if image_file.exists():
                model_result = self._run_model_confirmation(
                    image_file=image_file,
                    target_description=target_description,
                    axis_payload=axis_payload,
                    context=context or {},
                    fallback_range=fallback_range,
                )
                if model_result is not None:
                    confirmed_min = model_result["confirmed_axis_min"]
                    confirmed_max = model_result["confirmed_axis_max"]
                    notes = model_result["notes"]
                    decision_mode = "model"

        if confirmed_max <= confirmed_min:
            confirmed_min, confirmed_max = fallback_min, fallback_max
            notes = "model range invalid; fallback to axis payload range"

        confirmed_range = [float(confirmed_min), float(confirmed_max)]
        result = {
            "axis": axis,
            "target_description": target_description,
            "confirmed_axis_min": float(confirmed_min),
            "confirmed_axis_max": float(confirmed_max),
            "confirmed_axis_range": confirmed_range,
            "confirmed_axis_code": f"ax.set_{axis}lim({confirmed_min:g}, {confirmed_max:g})",
            "notes": notes,
            "decision_mode": decision_mode,
            "image_path": str(image_path),
            "guided_image_path": str(axis_payload.get("axis_focus_guided_path", "")),
            "axis_focus_path": str(axis_payload.get("axis_focus_path", "")),
            "axis_payload_summary": {
                "visible_ticks": axis_payload.get("visible_ticks", []),
                "tick_step": axis_payload.get("tick_step", 0.0),
                "estimated_axis_min": axis_payload.get("estimated_axis_min"),
                "estimated_axis_max": axis_payload.get("estimated_axis_max"),
                "suggested_axis_range": axis_payload.get("suggested_axis_range", []),
                "probe_values": axis_payload.get("probe_values", []),
                "probe_points": axis_payload.get("probe_points", []),
            },
            "context": context or {},
        }
        log_kv(
            self.logger,
            "axis_confirm_tool_completed",
            axis=axis,
            decision_mode=decision_mode,
            confirmed_axis_min=result["confirmed_axis_min"],
            confirmed_axis_max=result["confirmed_axis_max"],
        )
        return result

    def _run_model_confirmation(
        self,
        image_file: Path,
        target_description: str,
        axis_payload: dict[str, Any],
        context: dict[str, Any],
        fallback_range: tuple[float, float],
    ) -> dict[str, Any] | None:
        """Call execution model for axis range confirmation from guided image."""
        system_prompt = self.prompt_builder.build_system_prompt()
        user_payload = self.prompt_builder.build_user_payload(
            target_description=target_description,
            axis_payload=axis_payload,
        )
        user_text = self.prompt_builder.build_user_text(user_payload)
        messages = [
            ModelMessage(role="system", content=system_prompt),
            ModelMessage(
                role="user",
                content=[
                    TextContentPart(text=user_text),
                    ImageContentPart(image_url=self._image_to_data_url(image_file)),
                ],
            ),
        ]
        request = ModelRequest(
            model_name=self.model_name,
            messages=messages,
            temperature=self.temperature,
        )
        try:
            response = self.model_client.generate(request)
            parsed = json.loads(response.content)
            self._save_model_debug_artifact(
                context=context,
                image_file=image_file,
                system_prompt=system_prompt,
                user_payload=user_payload,
                response_text=response.content,
            )
        except Exception as exc:  # noqa: BLE001
            log_kv(self.logger, "axis_confirm_tool_model_failed", reason=str(exc))
            return None
        if not isinstance(parsed, dict):
            return None
        try:
            confirmed_min = float(parsed.get("confirmed_axis_min"))
            confirmed_max = float(parsed.get("confirmed_axis_max"))
        except (TypeError, ValueError):
            return None
        notes = str(parsed.get("notes", "")).strip() or "model confirmed axis range from guided chart image"
        return {
            "confirmed_axis_min": confirmed_min,
            "confirmed_axis_max": confirmed_max,
            "notes": notes,
        }

    def _fallback_axis_range(self, axis_payload: dict[str, Any]) -> tuple[float, float]:
        """Build stable fallback range from axis tool payload."""
        suggested = axis_payload.get("suggested_axis_range", [])
        if isinstance(suggested, list) and len(suggested) == 2:
            try:
                left = float(suggested[0])
                right = float(suggested[1])
                if right > left:
                    return left, right
            except (TypeError, ValueError):
                pass
        try:
            est_min = float(axis_payload.get("estimated_axis_min"))
            est_max = float(axis_payload.get("estimated_axis_max"))
            if est_max > est_min:
                return est_min, est_max
        except (TypeError, ValueError):
            pass
        visible = axis_payload.get("visible_ticks", [])
        if isinstance(visible, list):
            numeric = [float(item) for item in visible if isinstance(item, (int, float))]
            if numeric:
                low = min(numeric)
                high = max(numeric)
                step = float(axis_payload.get("tick_step", 1.0) or 1.0)
                if high <= low:
                    high = low + max(1.0, step)
                return low - max(1.0, step), high + max(1.0, step)
        return 0.0, 1.0

    def _ensure_model_runtime(self) -> bool:
        """Initialize execution model runtime lazily for axis confirmation."""
        if self._model_runtime_initialized:
            return self._model_enabled and self.model_client is not None
        self._model_runtime_initialized = True
        try:
            if not load_execution_model_enabled():
                raise ValueError("CHARTCRAFT_ENABLE_EXECUTION_MODEL is disabled")
            config = load_code_generator_config()
            if config.provider != "openai_compatible":
                raise ValueError(f"Unsupported CHARTCRAFT_MODEL_PROVIDER: {config.provider}")
            self.model_client = OpenAICompatibleModelClient(
                api_key=config.api_key,
                base_url=config.base_url,
                timeout_seconds=config.timeout_seconds,
                default_headers=config.default_headers,
            )
            self.model_name = load_execution_model_name()
            self.temperature = load_execution_temperature()
            self._model_enabled = True
        except Exception as exc:  # noqa: BLE001
            self._model_enabled = False
            log_kv(self.logger, "axis_confirm_tool_model_runtime_disabled", reason=str(exc))
        return self._model_enabled and self.model_client is not None

    def _image_to_data_url(self, path: Path) -> str:
        """Encode image file into data URL for multimodal request."""
        suffix = path.suffix.lower()
        if suffix in {".jpg", ".jpeg"}:
            mime = "image/jpeg"
        elif suffix == ".webp":
            mime = "image/webp"
        else:
            mime = "image/png"
        payload = base64.b64encode(path.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{payload}"

    def _save_model_debug_artifact(
        self,
        *,
        context: dict[str, Any],
        image_file: Path,
        system_prompt: str,
        user_payload: dict[str, Any],
        response_text: str,
    ) -> None:
        """Persist axis-confirm model I/O artifact for prompt debugging."""
        case_dir = str(context.get("case_dir", "")).strip()
        png_stem = str(context.get("png_stem", "")).strip() or image_file.stem
        if not case_dir:
            return
        debug_dir = Path(case_dir) / "tool_history"
        debug_dir.mkdir(parents=True, exist_ok=True)
        debug_path = debug_dir / f"axis_confirm_model_debug_{png_stem}.json"
        payload = {
            "image_path": str(image_file),
            "system_prompt": system_prompt,
            "user_payload": user_payload,
            "model_response_text": response_text,
            "model_name": self.model_name,
            "temperature": self.temperature,
        }
        debug_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
