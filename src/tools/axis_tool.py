"""Local axis analysis tool based on OCR-enriched bbox artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from statistics import median
from typing import Any

from PIL import Image

from src.execution.logging_utils import get_logger, log_kv


class AxisTool:
    """Analyze axis ticks/scale from local OCR-enriched detections."""

    def __init__(self) -> None:
        """Initialize tool logger."""
        self.logger = get_logger(__name__)

    def run(
        self,
        image_path: str,
        axis: str = "y",
        target_role: str = "min",
        probe_values: list[float] | None = None,
        output_dir: str | None = None,
        ocr_tool_history_path: str = "",
    ) -> dict[str, Any]:
        """Execute local axis analysis and return structured output."""
        if axis not in {"x", "y"}:
            raise ValueError("axis must be 'x' or 'y'")
        tick_label = "ylabel" if axis == "y" else "xlabel"
        detections = self._load_detections(ocr_tool_history_path)
        tick_items = self._extract_tick_items(detections, tick_label)
        visible_ticks = sorted({item["value"] for item in tick_items})
        tick_step = 0.0
        if len(visible_ticks) >= 2:
            diffs = [abs(visible_ticks[i + 1] - visible_ticks[i]) for i in range(len(visible_ticks) - 1)]
            tick_step = float(median(diffs))
        estimated_axis_min = None
        if visible_ticks:
            if tick_step > 0:
                estimated_axis_min = visible_ticks[0] - tick_step
            else:
                estimated_axis_min = visible_ticks[0]

        axis_focus_path = None
        if output_dir and tick_items:
            axis_focus_path = self._save_axis_focus_crop(
                image_path=image_path,
                tick_items=tick_items,
                axis=axis,
                output_dir=output_dir,
            )

        result = {
            "image_path": image_path,
            "axis": axis,
            "target_role": target_role,
            "visible_ticks": visible_ticks,
            "tick_step": tick_step,
            "tick_items": tick_items,
            "estimated_axis_min": estimated_axis_min,
            "probe_values": [float(value) for value in (probe_values or [])],
            "axis_focus_path": axis_focus_path,
            "axis_focus_guided_path": None,
            "guidance": {
                "local_axis_analysis": True,
                "preserve_visible_tick_labels": True,
                "suggest_setting_explicit_ticks": bool(visible_ticks),
            },
        }
        log_kv(
            self.logger,
            "axis_tool_completed",
            image_path=image_path,
            axis=axis,
            visible_tick_count=len(result.get("visible_ticks", [])),
        )
        return result

    def _load_detections(self, ocr_tool_history_path: str) -> list[dict[str, Any]]:
        """Load normalized detections from OCR tool history JSON."""
        if not ocr_tool_history_path:
            return []
        path = Path(ocr_tool_history_path)
        if not path.exists():
            return []
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            return []
        detections = payload.get("detections")
        if isinstance(detections, list):
            return [item for item in detections if isinstance(item, dict)]
        items = payload.get("items")
        if isinstance(items, list):
            return [item for item in items if isinstance(item, dict)]
        return []

    def _extract_tick_items(
        self,
        detections: list[dict[str, Any]],
        tick_label: str,
    ) -> list[dict[str, Any]]:
        """Extract numeric axis tick candidates from detections."""
        tick_items: list[dict[str, Any]] = []
        for item in detections:
            label = str(item.get("label", "")).strip()
            if label != tick_label:
                continue
            value = self._parse_numeric(str(item.get("ocr_text", "")))
            if value is None:
                continue
            box = item.get("box_xyxy_pixel") or item.get("pixel_box") or {}
            if not isinstance(box, dict):
                box = {}
            tick_items.append(
                {
                    "value": value,
                    "ocr_text": str(item.get("ocr_text", "")),
                    "pixel_box": {
                        "left": float(box.get("left", 0.0)),
                        "top": float(box.get("top", 0.0)),
                        "right": float(box.get("right", 0.0)),
                        "bottom": float(box.get("bottom", 0.0)),
                    },
                }
            )
        tick_items.sort(key=lambda tick: tick["value"])
        return tick_items

    def _parse_numeric(self, text: str) -> float | None:
        """Parse numeric value from noisy OCR text."""
        cleaned = text.strip().replace("@", "").replace("O", "0").replace("o", "0")
        cleaned = cleaned.replace("l", "1").replace("I", "1").replace(",", "")
        for token in [cleaned, *cleaned.split()]:
            if not token:
                continue
            try:
                return float(token)
            except ValueError:
                continue
        return None

    def _save_axis_focus_crop(
        self,
        image_path: str,
        tick_items: list[dict[str, Any]],
        axis: str,
        output_dir: str,
    ) -> str:
        """Save an axis-focused crop image around detected tick labels."""
        image = Image.open(image_path).convert("RGB")
        width, height = image.size
        left = min(item["pixel_box"]["left"] for item in tick_items)
        top = min(item["pixel_box"]["top"] for item in tick_items)
        right = max(item["pixel_box"]["right"] for item in tick_items)
        bottom = max(item["pixel_box"]["bottom"] for item in tick_items)
        margin = 20
        if axis == "y":
            crop_box = (
                int(max(0, left - margin)),
                int(max(0, top - margin)),
                int(min(width, right + 120)),
                int(min(height, bottom + margin)),
            )
        else:
            crop_box = (
                int(max(0, left - margin)),
                int(max(0, top - 80)),
                int(min(width, right + margin)),
                int(min(height, bottom + 80)),
            )
        crop = image.crop(crop_box)
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        output_path = out_dir / f"{Path(image_path).stem}_{axis}_axis_focus.png"
        crop.save(output_path)
        return str(output_path)
