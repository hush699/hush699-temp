"""Local segmentation verification tool."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from src.execution.config import (
    load_code_generator_config,
    load_execution_model_enabled,
    load_execution_model_name,
    load_execution_temperature,
)
from src.execution.logging_utils import get_logger, log_kv
from src.execution.model_client import OpenAICompatibleModelClient
from src.schemas.model import ImageContentPart, ModelMessage, ModelRequest, TextContentPart


class VerifyTool:
    """Verify segmented target usability and propose refined bbox when needed."""

    def __init__(self) -> None:
        """Initialize tool logger."""
        self.logger = get_logger(__name__)
        self.model_client: OpenAICompatibleModelClient | None = None
        self.model_name = ""
        self.temperature = 0.0
        self._model_runtime_initialized = False
        self._model_enabled = False

    def run(
        self,
        image_path: str,
        target_description: str,
        current_box_xyxy_norm: list[float],
        mask_path: str,
        overlay_path: str,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Evaluate mask usability and optionally run model-based visual verification."""
        refined_box = self._normalize_box(current_box_xyxy_norm)
        ready_for_next_step = False
        needs_refinement = True
        notes = "mask file is missing"
        isolated_crop_path = ""
        decision_mode = "heuristic"
        context_data = context or {}

        mask_file = Path(mask_path)
        image_file = Path(image_path)
        if mask_file.exists() and image_file.exists():
            mask = np.array(Image.open(mask_file).convert("L"))
            ys, xs = np.where(mask > 0)
            if len(xs) > 0 and len(ys) > 0:
                with Image.open(image_file) as source_image:
                    width, height = source_image.size
                mask_box = [
                    float(xs.min()) / max(1, width),
                    float(ys.min()) / max(1, height),
                    float(xs.max()) / max(1, width),
                    float(ys.max()) / max(1, height),
                ]
                mask_box = self._normalize_box(mask_box)
                iou = self._bbox_iou(refined_box, mask_box)
                refined_box = mask_box if iou < 0.05 else refined_box
                ready_for_next_step = iou >= 0.05
                needs_refinement = not ready_for_next_step
                notes = (
                    "mask overlaps current bbox and is usable"
                    if ready_for_next_step
                    else "mask suggests different target region; refine bbox"
                )
                isolated_crop_path = self._build_isolated_crop(image_file, mask_file)
            else:
                notes = "segmentation mask has no foreground pixels"

        bbox_focus_path = ""
        if bool(context_data.get("use_model_judge", False)):
            model_result = self._run_model_judge(
                target_description=target_description,
                current_box_xyxy_norm=refined_box,
                image_path=image_path,
                overlay_path=overlay_path,
                mask_path=mask_path,
                context=context_data,
            )
            if model_result is not None:
                bbox_focus_path = str(model_result.get("bbox_focus_path", "")).strip()
                decision_mode = "model"
                ready_for_next_step = bool(model_result.get("is_match", False))
                needs_refinement = not ready_for_next_step
                notes = str(model_result.get("notes", "")).strip() or (
                    "model judged target coverage sufficient for downstream color extraction"
                    if ready_for_next_step
                    else "model judged target coverage insufficient; refine bbox"
                )
                model_box = model_result.get("refined_box_xyxy_norm", refined_box)
                if isinstance(model_box, list) and len(model_box) == 4:
                    refined_box = self._normalize_box([float(v) for v in model_box])

        result = {
            "ready_for_next_step": ready_for_next_step,
            "needs_refinement": needs_refinement,
            "refined_box_xyxy_norm": refined_box,
            "notes": notes,
            "is_match": ready_for_next_step,
            "target_description": target_description,
            "isolated_crop_path": isolated_crop_path,
            "image_path": image_path,
            "mask_path": mask_path,
            "overlay_path": overlay_path,
            "bbox_focus_path": bbox_focus_path,
            "context": context_data,
            "decision_mode": decision_mode,
        }
        log_kv(
            self.logger,
            "verify_tool_completed",
            image_path=image_path,
            ready_for_next_step=bool(result.get("ready_for_next_step", False)),
            needs_refinement=bool(result.get("needs_refinement", False)),
            decision_mode=decision_mode,
        )
        return result

    def _run_model_judge(
        self,
        target_description: str,
        current_box_xyxy_norm: list[float],
        image_path: str,
        overlay_path: str,
        mask_path: str,
        context: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Use the execution model to judge target coverage and suggest bbox refinement."""
        if not self._ensure_model_runtime():
            return None
        if self.model_client is None:
            return None

        overlay_file = Path(overlay_path)
        image_file = Path(image_path)
        if overlay_file.exists():
            model_image_file = overlay_file
        elif image_file.exists():
            model_image_file = image_file
        else:
            return None
        image_parts: list[ImageContentPart] = [ImageContentPart(image_url=self._image_to_data_url(model_image_file))]

        system_prompt = (
            "You are a verification assistant for chart segmentation. "
            "Return strict JSON only with keys: "
            "is_match (bool), refined_box_xyxy_norm (list of 4 normalized floats in [0,1]), notes (short string). "
            "Judgement rule: if the segmented region already covers at least part of the intended target "
            "enough for downstream color extraction, set is_match=true. "
            "When refining bbox, use spatial relations between the current bbox and provided reference bboxes."
        )
        image_notes = (
            "Image 1 is segmentation overlay from the current attempt. "
            "The green rectangle marks the current bbox from the previous step.\n"
        )
        goal_text = str(context.get("goal", "")).strip()
        check_text = str(context.get("check", "")).strip()
        goal_block = ""
        if goal_text:
            goal_block += f"Primary goal: {goal_text}\n"
        if check_text:
            goal_block += f"Verification criteria: {check_text}\n"
        spatial_reference_text = self._build_spatial_reference_text(context)
        user_text = (
            f"Target description: {target_description}\n"
            f"Current bbox xyxy norm: {current_box_xyxy_norm}\n"
            f"{goal_block}"
            f"{image_notes}"
            "First, check whether the previous-step bbox (the green rectangle) already covers the target.\n"
            f"{spatial_reference_text}"
            "If is_match=false, use candidate_bboxes and layout_hints to reason about relative position and "
            "compute a new bbox that encloses the intended target. Do not only make minor tweaks to existing "
            "candidate boxes."
        )
        messages = [
            ModelMessage(role="system", content=system_prompt),
            ModelMessage(
                role="user",
                content=[TextContentPart(text=user_text), *image_parts],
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
        except Exception as exc:  # noqa: BLE001
            log_kv(self.logger, "verify_tool_model_judge_failed", reason=str(exc))
            return None
        if not isinstance(parsed, dict):
            return None

        is_match = bool(parsed.get("is_match", False))
        notes = str(parsed.get("notes", "")).strip()
        refined = parsed.get("refined_box_xyxy_norm", current_box_xyxy_norm)
        if not isinstance(refined, list) or len(refined) != 4:
            refined = current_box_xyxy_norm
        refined_box = self._normalize_box([float(v) for v in refined])
        return {
            "is_match": is_match,
            "notes": notes,
            "refined_box_xyxy_norm": refined_box,
            "bbox_focus_path": "",
        }

    def _build_spatial_reference_text(self, context: dict[str, Any]) -> str:
        """Build compact spatial reference text for verify-model refinement guidance."""
        raw_reference = context.get("spatial_reference")
        if not isinstance(raw_reference, dict):
            return ""
        candidate_bboxes = raw_reference.get("candidate_bboxes", [])
        layout_hints = raw_reference.get("layout_hints", {})
        compact_candidates: list[dict[str, Any]] = []
        if isinstance(candidate_bboxes, list):
            for item in candidate_bboxes[:40]:
                if not isinstance(item, dict):
                    continue
                box_norm = item.get("box_norm", [])
                text = str(item.get("text", "")).strip()
                if not isinstance(box_norm, list) or len(box_norm) != 4:
                    continue
                if not all(isinstance(value, (int, float)) for value in box_norm):
                    continue
                compact_candidates.append(
                    {
                        "text": text[:80],
                        "box_norm": [float(value) for value in box_norm],
                    }
                )
        if not compact_candidates and not isinstance(layout_hints, dict):
            return ""
        payload = {
            "candidate_bboxes": compact_candidates,
            "layout_hints": layout_hints if isinstance(layout_hints, dict) else {},
        }
        return f"Spatial reference bboxes: {json.dumps(payload, ensure_ascii=False)}\n"

    def _ensure_model_runtime(self) -> bool:
        """Initialize model runtime lazily for verify-time visual judgement."""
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
            log_kv(self.logger, "verify_tool_model_runtime_disabled", reason=str(exc))
        return self._model_enabled and self.model_client is not None

    def _resolve_bbox_crop_path(self, mask_path: str, context: dict[str, Any]) -> Path | None:
        """Resolve bbox-crop image path from explicit context or segment summary artifact."""
        explicit = str(context.get("bbox_crop_path", "")).strip()
        if explicit:
            explicit_path = Path(explicit)
            if explicit_path.exists():
                return explicit_path

        summary_path = str(context.get("summary_json_path", "")).strip()
        if summary_path:
            summary_file = Path(summary_path)
            if summary_file.exists():
                try:
                    payload = json.loads(summary_file.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001
                    payload = {}
                if isinstance(payload, dict):
                    candidate = str(payload.get("bbox_crop_path", "")).strip()
                    if candidate:
                        candidate_path = Path(candidate)
                        if candidate_path.exists():
                            return candidate_path

        mask_file = Path(mask_path)
        if mask_file.exists():
            candidate_path = mask_file.with_name(mask_file.stem.replace("_mask", "_bbox_crop") + ".png")
            if candidate_path.exists():
                return candidate_path
        return None

    def _image_to_data_url(self, path: Path) -> str:
        """Encode local image into a data URL for multimodal model requests."""
        suffix = path.suffix.lower()
        if suffix in {".jpg", ".jpeg"}:
            mime = "image/jpeg"
        elif suffix == ".webp":
            mime = "image/webp"
        else:
            mime = "image/png"
        payload = base64.b64encode(path.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{payload}"

    def _save_bbox_focus_image(self, image_path: Path, bbox_xyxy_norm: list[float], mask_path: str) -> Path:
        """Render full image with highlighted bbox and save it for inspection."""
        with Image.open(image_path).convert("RGB") as source:
            width, height = source.size
            x0 = max(0, min(width - 1, int(round(float(bbox_xyxy_norm[0]) * width))))
            y0 = max(0, min(height - 1, int(round(float(bbox_xyxy_norm[1]) * height))))
            x1 = max(x0 + 1, min(width, int(round(float(bbox_xyxy_norm[2]) * width))))
            y1 = max(y0 + 1, min(height, int(round(float(bbox_xyxy_norm[3]) * height))))

            canvas = source.convert("RGBA")
            overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay)
            draw.rectangle((x0, y0, x1, y1), fill=(255, 87, 34, 58), outline=(255, 87, 34, 220), width=3)
            draw.text((x0, max(0, y0 - 16)), "current_bbox", fill=(255, 87, 34, 230))
            rendered = Image.alpha_composite(canvas, overlay).convert("RGB")
        mask_file = Path(mask_path)
        if mask_file.exists():
            output_path = mask_file.with_name(mask_file.stem.replace("_mask", "_verify_bbox_focus") + ".png")
        else:
            output_path = image_path.with_name(image_path.stem + "_verify_bbox_focus.png")
        rendered.save(output_path)
        return output_path

    def _normalize_box(self, box: list[float]) -> list[float]:
        """Normalize bbox values into valid [0,1] xyxy."""
        if len(box) != 4:
            return [0.0, 0.0, 1.0, 1.0]
        left, top, right, bottom = [float(value) for value in box]
        left = max(0.0, min(1.0, left))
        top = max(0.0, min(1.0, top))
        right = max(left + 0.001, min(1.0, right))
        bottom = max(top + 0.001, min(1.0, bottom))
        return [round(left, 6), round(top, 6), round(right, 6), round(bottom, 6)]

    def _bbox_iou(self, box_a: list[float], box_b: list[float]) -> float:
        """Compute IoU between two normalized xyxy boxes."""
        ax1, ay1, ax2, ay2 = box_a
        bx1, by1, bx2, by2 = box_b
        ix1 = max(ax1, bx1)
        iy1 = max(ay1, by1)
        ix2 = min(ax2, bx2)
        iy2 = min(ay2, by2)
        if ix2 <= ix1 or iy2 <= iy1:
            return 0.0
        intersection = (ix2 - ix1) * (iy2 - iy1)
        area_a = max(0.0, (ax2 - ax1) * (ay2 - ay1))
        area_b = max(0.0, (bx2 - bx1) * (by2 - by1))
        union = area_a + area_b - intersection
        if union <= 0:
            return 0.0
        return float(intersection / union)

    def _build_isolated_crop(self, image_path: Path, mask_path: Path) -> str:
        """Create white-background isolated crop from mask."""
        image = Image.open(image_path).convert("RGBA")
        mask = Image.open(mask_path).convert("L")
        bbox = mask.getbbox()
        if not bbox:
            return ""
        x0, y0, x1, y1 = bbox
        pad = 6
        x0 = max(0, x0 - pad)
        y0 = max(0, y0 - pad)
        x1 = min(mask.width, x1 + pad)
        y1 = min(mask.height, y1 + pad)
        isolated = image.copy()
        isolated.putalpha(mask)
        white_bg = Image.new("RGBA", isolated.size, (255, 255, 255, 255))
        white_bg.alpha_composite(isolated)
        crop = white_bg.crop((x0, y0, x1, y1)).convert("RGB")
        output_path = mask_path.with_name(mask_path.stem.replace("_mask", "_isolated_crop_white") + ".png")
        crop.save(output_path)
        return str(output_path)
