"""Local axis analysis tool based on OCR-enriched bbox artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from statistics import median
import math
from typing import Any

from PIL import Image, ImageDraw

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
        estimated_axis_max = None
        suggested_axis_range: list[float] = []
        suggested_axis_code = ""
        estimation_note = ""

        if visible_ticks:
            if tick_step > 0 and axis == "y" and tick_items:
                image_height = self._read_image_height(image_path)
                plot_bottom_y = self._estimate_plot_bottom_y(detections, image_height)
                plot_top_y = self._estimate_plot_top_y(detections, tick_items)
                lowest_tick = tick_items[0]
                highest_tick = tick_items[-1]
                step_pixels = self._estimate_step_pixels(tick_items, axis)
                if step_pixels > 0:
                    gap_below = max(0.0, plot_bottom_y - float(lowest_tick["center_y"]))
                    gap_above = max(0.0, float(highest_tick["center_y"]) - plot_top_y)
                    estimated_axis_min = visible_ticks[0] - (gap_below / step_pixels) * tick_step
                    estimated_axis_max = visible_ticks[-1] + (gap_above / step_pixels) * tick_step
                    estimation_note = "estimated_from_tick_pixel_gap"
                else:
                    estimated_axis_min = visible_ticks[0] - tick_step
                    estimated_axis_max = visible_ticks[-1] + tick_step
                    estimation_note = "estimated_from_visible_ticks_no_pixel_step"
            else:
                if tick_step > 0:
                    estimated_axis_min = visible_ticks[0] - tick_step
                    estimated_axis_max = visible_ticks[-1] + tick_step
                    estimation_note = "estimated_from_visible_ticks"
                else:
                    estimated_axis_min = visible_ticks[0]
                    estimated_axis_max = visible_ticks[-1]
                    estimation_note = "single_tick_visible"

            if tick_step > 0 and estimated_axis_min is not None and estimated_axis_max is not None:
                granularity = tick_step / 2.0
                suggested_start = self._round_up_to_granularity(estimated_axis_min, granularity)
                suggested_end = self._round_up_to_granularity(estimated_axis_max, granularity)
                if suggested_end <= suggested_start:
                    suggested_end = suggested_start + max(granularity, tick_step)
                suggested_axis_range = [float(suggested_start), float(suggested_end)]
                suggested_axis_code = (
                    f"ax.set_{axis}lim({suggested_axis_range[0]:g}, {suggested_axis_range[1]:g})"
                    if axis in {"x", "y"}
                    else ""
                )
            elif estimated_axis_min is not None and estimated_axis_max is not None:
                suggested_axis_range = [float(estimated_axis_min), float(estimated_axis_max)]
                suggested_axis_code = (
                    f"ax.set_{axis}lim({suggested_axis_range[0]:g}, {suggested_axis_range[1]:g})"
                    if axis in {"x", "y"}
                    else ""
                )

        normalized_probe_values = [float(value) for value in (probe_values or []) if isinstance(value, (int, float))]
        probe_points: list[dict[str, Any]] = []
        axis_focus_path = None
        axis_focus_guided_path = None
        if output_dir and tick_items:
            crop, crop_box = self._build_axis_focus_crop(
                image_path=image_path,
                tick_items=tick_items,
                axis=axis,
            )
            out_dir = Path(output_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            base_name = f"{Path(image_path).stem}_{axis}_axis_focus"
            axis_focus_path_obj = out_dir / f"{base_name}.png"
            crop.save(axis_focus_path_obj)
            axis_focus_path = str(axis_focus_path_obj)

            if normalized_probe_values:
                probe_points = self._build_probe_points(
                    axis=axis,
                    tick_items=tick_items,
                    probe_values=normalized_probe_values,
                    crop_box=crop_box,
                    crop_size=crop.size,
                )
                if probe_points:
                    guided = self._draw_probe_guides(axis=axis, crop=crop, probe_points=probe_points)
                    axis_focus_guided_path_obj = out_dir / f"{base_name}_guided.png"
                    guided.save(axis_focus_guided_path_obj)
                    axis_focus_guided_path = str(axis_focus_guided_path_obj)

        result = {
            "image_path": image_path,
            "axis": axis,
            "target_role": target_role,
            "visible_ticks": visible_ticks,
            "tick_step": tick_step,
            "tick_items": tick_items,
            "estimated_axis_min": estimated_axis_min,
            "estimated_axis_max": estimated_axis_max,
            "suggested_axis_range": suggested_axis_range,
            "suggested_axis_code": suggested_axis_code,
            "estimation_note": estimation_note,
            "probe_values": normalized_probe_values,
            "probe_points": probe_points,
            "axis_focus_path": axis_focus_path,
            "axis_focus_guided_path": axis_focus_guided_path,
            "guidance": {
                "local_axis_analysis": True,
                "preserve_visible_tick_labels": True,
                "suggest_setting_explicit_ticks": bool(visible_ticks),
                "prioritize_axis_code_range_estimation": True,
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
            text = self._extract_item_text(item)
            value = self._parse_numeric(text)
            if value is None:
                continue
            box = item.get("box_xyxy_pixel") or item.get("pixel_box") or {}
            if not isinstance(box, dict):
                box = {}
            tick_items.append(
                {
                    "value": value,
                    "ocr_text": text,
                    "pixel_box": {
                        "left": float(box.get("left", 0.0)),
                        "top": float(box.get("top", 0.0)),
                        "right": float(box.get("right", 0.0)),
                        "bottom": float(box.get("bottom", 0.0)),
                    },
                    "center_x": (float(box.get("left", 0.0)) + float(box.get("right", 0.0))) / 2.0,
                    "center_y": (float(box.get("top", 0.0)) + float(box.get("bottom", 0.0))) / 2.0,
                }
            )
        tick_items.sort(key=lambda tick: tick["value"])
        return tick_items

    def _extract_item_text(self, item: dict[str, Any]) -> str:
        """Extract OCR text from either normalized or nested OCR payload."""
        text = str(item.get("ocr_text", "")).strip()
        if text:
            return text
        ocr = item.get("ocr")
        if isinstance(ocr, dict):
            nested = str(ocr.get("text", "")).strip()
            if nested:
                return nested
        return ""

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

    def _build_axis_focus_crop(
        self,
        image_path: str,
        tick_items: list[dict[str, Any]],
        axis: str,
    ) -> tuple[Image.Image, tuple[int, int, int, int]]:
        """Build axis-focused crop image and crop box around detected tick labels."""
        image = Image.open(image_path).convert("RGB")
        width, height = image.size
        left = min(item["pixel_box"]["left"] for item in tick_items)
        right = max(item["pixel_box"]["right"] for item in tick_items)
        tick_top = min(item["pixel_box"]["top"] for item in tick_items)
        tick_bottom = max(item["pixel_box"]["bottom"] for item in tick_items)
        margin = 20
        # Keep full vertical extent to avoid clipping probe lines above/below visible ticks.
        top = 0
        bottom = height
        if axis == "y":
            crop_box = (
                int(max(0, left - margin)),
                int(top),
                int(min(width, right + 120)),
                int(bottom),
            )
        else:
            # Keep full horizontal extent so x-axis range probes can extend beyond visible ticks.
            crop_box = (
                0,
                int(max(0, tick_top - 80)),
                int(width),
                int(min(height, tick_bottom + margin)),
            )
        return image.crop(crop_box), crop_box

    def _build_probe_points(
        self,
        axis: str,
        tick_items: list[dict[str, Any]],
        probe_values: list[float],
        crop_box: tuple[int, int, int, int],
        crop_size: tuple[int, int],
    ) -> list[dict[str, Any]]:
        """Project axis values into crop-pixel coordinates for guided overlays."""
        points: list[dict[str, Any]] = []
        if not tick_items or not probe_values:
            return points
        sorted_ticks = sorted(tick_items, key=lambda item: item["value"])
        min_value = sorted_ticks[0]["value"]
        max_value = sorted_ticks[-1]["value"]
        crop_left, crop_top, _, _ = crop_box
        crop_width, crop_height = crop_size
        for value in probe_values:
            axis_pixel = self._project_axis_value_to_pixel(axis, value, sorted_ticks)
            if axis_pixel is None:
                continue
            if axis == "y":
                crop_x = min(crop_width - 1, max(0.0, 18.0))
                crop_y = min(crop_height - 1, max(0.0, axis_pixel - crop_top))
                relation = "inside"
                if value < min_value:
                    relation = "below_lowest_visible_tick"
                elif value > max_value:
                    relation = "above_highest_visible_tick"
            else:
                crop_x = min(crop_width - 1, max(0.0, axis_pixel - crop_left))
                crop_y = min(crop_height - 1, max(0.0, crop_height - 18.0))
                relation = "inside"
                if value < min_value:
                    relation = "left_of_lowest_visible_tick"
                elif value > max_value:
                    relation = "right_of_highest_visible_tick"
            points.append(
                {
                    "value": value,
                    "axis_pixel": round(axis_pixel, 2),
                    "crop_pixel": {"x": round(float(crop_x), 2), "y": round(float(crop_y), 2)},
                    "relation_to_visible_ticks": relation,
                }
            )
        return points

    def _project_axis_value_to_pixel(
        self,
        axis: str,
        value: float,
        sorted_ticks: list[dict[str, Any]],
    ) -> float | None:
        """Project one axis value to a pixel coordinate by interpolation/extrapolation."""
        if not sorted_ticks:
            return None
        coordinate_key = "center_y" if axis == "y" else "center_x"
        if len(sorted_ticks) == 1:
            return float(sorted_ticks[0][coordinate_key])

        for left_item, right_item in zip(sorted_ticks[:-1], sorted_ticks[1:]):
            left_value = float(left_item["value"])
            right_value = float(right_item["value"])
            if left_value <= value <= right_value and right_value != left_value:
                ratio = (value - left_value) / (right_value - left_value)
                left_coord = float(left_item[coordinate_key])
                right_coord = float(right_item[coordinate_key])
                return left_coord + (right_coord - left_coord) * ratio

        value_diffs = [
            abs(float(sorted_ticks[i + 1]["value"]) - float(sorted_ticks[i]["value"]))
            for i in range(len(sorted_ticks) - 1)
            if float(sorted_ticks[i + 1]["value"]) != float(sorted_ticks[i]["value"])
        ]
        pixel_diffs = [
            abs(float(sorted_ticks[i + 1][coordinate_key]) - float(sorted_ticks[i][coordinate_key]))
            for i in range(len(sorted_ticks) - 1)
        ]
        if not value_diffs or not pixel_diffs:
            return float(sorted_ticks[0][coordinate_key])
        step_value = float(median(value_diffs))
        step_pixels = float(median(pixel_diffs))
        if step_value <= 0 or step_pixels <= 0:
            return float(sorted_ticks[0][coordinate_key])

        lowest = sorted_ticks[0]
        highest = sorted_ticks[-1]
        if value < float(lowest["value"]):
            delta_steps = (float(lowest["value"]) - value) / step_value
            if axis == "y":
                return float(lowest[coordinate_key]) + step_pixels * delta_steps
            return float(lowest[coordinate_key]) - step_pixels * delta_steps
        delta_steps = (value - float(highest["value"])) / step_value
        if axis == "y":
            return float(highest[coordinate_key]) - step_pixels * delta_steps
        return float(highest[coordinate_key]) + step_pixels * delta_steps

    def _draw_probe_guides(
        self,
        axis: str,
        crop: Image.Image,
        probe_points: list[dict[str, Any]],
    ) -> Image.Image:
        """Draw probe guides and value markers on the axis crop."""
        guided = crop.copy()
        draw = ImageDraw.Draw(guided)
        width, height = guided.size
        for point in probe_points:
            x = float(point["crop_pixel"]["x"])
            y = float(point["crop_pixel"]["y"])
            if axis == "y":
                draw.line((0, y, width, y), fill=(56, 120, 216), width=1)
                draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill=(220, 64, 64))
                text_x = min(width - 32.0, x + 8.0)
                text_y = max(0.0, y - 16.0)
            else:
                draw.line((x, 0, x, height), fill=(56, 120, 216), width=1)
                draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill=(220, 64, 64))
                text_x = max(0.0, x + 6.0)
                text_y = max(0.0, height - 18.0)
            draw.text((text_x, text_y), str(point["value"]), fill=(32, 32, 32))
        return guided

    def _read_image_height(self, image_path: str) -> int:
        """Read image height with safe fallback."""
        try:
            return int(Image.open(image_path).convert("RGB").size[1])
        except Exception:  # noqa: BLE001
            return 1

    def _estimate_plot_bottom_y(self, detections: list[dict[str, Any]], image_height: int) -> float:
        """Estimate chart-plot bottom from x-label positions when available."""
        xlabels = []
        for item in detections:
            if str(item.get("label", "")).strip() != "xlabel":
                continue
            box = item.get("box_xyxy_pixel") or item.get("pixel_box") or {}
            if not isinstance(box, dict):
                continue
            try:
                xlabels.append(float(box.get("top", image_height - 1)))
            except (TypeError, ValueError):
                continue
        if xlabels:
            return max(0.0, min(xlabels) - 8.0)
        return float(max(0, image_height - 1))

    def _estimate_plot_top_y(
        self,
        detections: list[dict[str, Any]],
        tick_items: list[dict[str, Any]],
    ) -> float:
        """Estimate chart-plot top using chart title or visible tick trend."""
        title_bottoms = []
        for item in detections:
            if str(item.get("label", "")).strip() != "chart_title":
                continue
            box = item.get("box_xyxy_pixel") or item.get("pixel_box") or {}
            if not isinstance(box, dict):
                continue
            try:
                title_bottoms.append(float(box.get("bottom", 0.0)))
            except (TypeError, ValueError):
                continue
        if title_bottoms:
            return min(title_bottoms) + 20.0
        sorted_ticks = sorted(tick_items, key=lambda item: float(item.get("value", 0.0)))
        if len(sorted_ticks) >= 2:
            top_tick = sorted_ticks[-1]
            prev_tick = sorted_ticks[-2]
            step_pixels = abs(float(top_tick["center_y"]) - float(prev_tick["center_y"]))
            return max(0.0, float(top_tick["center_y"]) - step_pixels * 0.75)
        if sorted_ticks:
            return max(0.0, float(sorted_ticks[-1]["center_y"]) - 80.0)
        return 0.0

    def _estimate_step_pixels(self, tick_items: list[dict[str, Any]], axis: str) -> float:
        """Estimate median pixel step between adjacent numeric ticks."""
        if len(tick_items) < 2:
            return 0.0
        sorted_ticks = sorted(tick_items, key=lambda item: float(item.get("value", 0.0)))
        key = "center_y" if axis == "y" else "center_x"
        diffs = []
        for i in range(len(sorted_ticks) - 1):
            diffs.append(abs(float(sorted_ticks[i + 1][key]) - float(sorted_ticks[i][key])))
        if not diffs:
            return 0.0
        return float(median(diffs))

    def _round_up_to_granularity(self, value: float, granularity: float) -> float:
        """Round value up to a given granularity."""
        if granularity <= 0:
            return float(value)
        return float(math.ceil(value / granularity) * granularity)
