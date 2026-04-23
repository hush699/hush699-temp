"""Mask target colors while preserving non-target content and axis-like structures."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image

from src.execution.logging_utils import get_logger, log_kv


@dataclass(slots=True)
class LegendColorMaskResult:
    """Structured result for legend color masking in one bbox."""

    image_path: str
    bbox_xyxy_norm: list[float]
    bbox_xyxy_pixel: list[int]
    target_color_rgb: list[int] | None
    target_color_range_rgb: dict[str, list[int]] | None
    target_colors_rgb: list[list[int]]
    target_color_ranges_rgb: list[dict[str, list[int]]]
    background_color_rgb: list[int]
    color_tolerance: float
    replaced_pixel_count: int
    replaced_pixel_ratio: float
    axis_preserved_pixel_count: int
    target_matched_pixel_count: int
    mask_path: str
    roi_before_path: str
    roi_after_path: str
    masked_image_path: str
    summary_json_path: str


@dataclass(slots=True)
class LegendColorKeepOneOutput:
    """One output item from keep-one-color batch masking."""

    keep_target_index: int
    keep_target_type: str
    keep_color_rgb: list[int] | None
    keep_color_range_rgb: dict[str, list[int]] | None
    masked_target_colors_rgb: list[list[int]]
    masked_target_color_ranges_rgb: list[dict[str, list[int]]]
    result: LegendColorMaskResult


@dataclass(slots=True)
class LegendColorKeepEachResult:
    """Batch result that keeps each provided target color/range once."""

    image_path: str
    bbox_xyxy_norm: list[float]
    bbox_xyxy_pixel: list[int]
    outputs: list[LegendColorKeepOneOutput]
    summary_json_path: str


class LegendColorMaskTool:
    """Replace target colors with background color while preserving non-target + axes."""

    def __init__(self) -> None:
        """Initialize tool logger."""
        self.logger = get_logger(__name__)

    def run(
        self,
        image_path: str,
        bbox_xyxy_norm: list[float],
        target_color_rgb: list[int] | None,
        output_dir: str,
        label: str = "legend",
        color_tolerance: float = 20.0,
        background_rgb: list[int] | None = None,
        target_color_range_rgb: dict[str, list[int]] | None = None,
        target_colors_rgb: list[list[int]] | None = None,
        target_color_ranges_rgb: list[dict[str, list[int]]] | None = None,
        keep_axis: bool = True,
        axis_dark_luma_threshold: int = 120,
        axis_low_saturation_threshold: int = 22,
    ) -> LegendColorMaskResult:
        """Mask target colors in bbox and persist image/json artifacts."""
        if color_tolerance < 0:
            raise ValueError("color_tolerance must be non-negative.")

        input_path = Path(image_path).resolve()
        if not input_path.exists():
            raise FileNotFoundError(f"Input image not found: {input_path}")

        bbox_norm = self._validate_bbox_xyxy_norm(bbox_xyxy_norm)
        exact_colors, color_ranges, primary_color, primary_range = self._resolve_targets(
            target_color_rgb=target_color_rgb,
            target_color_range_rgb=target_color_range_rgb,
            target_colors_rgb=target_colors_rgb,
            target_color_ranges_rgb=target_color_ranges_rgb,
        )

        output_dir_path = Path(output_dir).resolve()
        output_dir_path.mkdir(parents=True, exist_ok=True)

        with Image.open(input_path).convert("RGB") as image:
            image_np = np.array(image)
        height, width = image_np.shape[:2]
        bbox_pixel = self._norm_to_pixel_bbox(bbox_norm, width, height)
        x0, y0, x1, y1 = bbox_pixel

        roi_before = image_np[y0:y1, x0:x1].copy()
        if roi_before.size == 0:
            raise ValueError("Resolved bbox produces empty ROI; check bbox_xyxy_norm.")

        if background_rgb is None:
            background_color = self._estimate_background_color(image_np)
        else:
            background_color = self._validate_rgb(background_rgb, field_name="background_rgb")

        target_match_mask_roi = self._build_target_match_mask(
            roi_before=roi_before,
            target_colors_rgb=exact_colors,
            color_tolerance=float(color_tolerance),
            target_color_ranges_rgb=color_ranges,
        )
        axis_keep_mask_roi = self._build_axis_keep_mask(
            roi_before=roi_before,
            axis_dark_luma_threshold=int(axis_dark_luma_threshold),
            axis_low_saturation_threshold=int(axis_low_saturation_threshold),
        )
        if not keep_axis:
            axis_keep_mask_roi = np.zeros_like(axis_keep_mask_roi, dtype=bool)

        replace_mask_roi = target_match_mask_roi & (~axis_keep_mask_roi)

        roi_after = roi_before.copy()
        roi_after[replace_mask_roi] = np.array(background_color, dtype=np.uint8)

        masked_image = image_np.copy()
        masked_image[y0:y1, x0:x1] = roi_after

        full_mask = np.zeros((height, width), dtype=np.uint8)
        full_mask[y0:y1, x0:x1] = replace_mask_roi.astype(np.uint8) * 255

        safe_label = self._sanitize_label(label)
        mask_path = output_dir_path / f"{safe_label}_mask.png"
        roi_before_path = output_dir_path / f"{safe_label}_roi_before.png"
        roi_after_path = output_dir_path / f"{safe_label}_roi_after.png"
        masked_image_path = output_dir_path / f"{safe_label}_masked_image.png"
        summary_json_path = output_dir_path / f"{safe_label}_summary.json"

        Image.fromarray(full_mask, mode="L").save(mask_path)
        Image.fromarray(roi_before, mode="RGB").save(roi_before_path)
        Image.fromarray(roi_after, mode="RGB").save(roi_after_path)
        Image.fromarray(masked_image, mode="RGB").save(masked_image_path)

        replaced_pixel_count = int(replace_mask_roi.sum())
        total_roi_pixels = int(replace_mask_roi.size)
        replaced_pixel_ratio = (
            float(replaced_pixel_count / total_roi_pixels) if total_roi_pixels else 0.0
        )
        axis_preserved_pixel_count = int((target_match_mask_roi & axis_keep_mask_roi).sum())
        target_matched_pixel_count = int(target_match_mask_roi.sum())

        result = LegendColorMaskResult(
            image_path=str(input_path),
            bbox_xyxy_norm=[float(value) for value in bbox_norm],
            bbox_xyxy_pixel=[int(value) for value in bbox_pixel],
            target_color_rgb=primary_color,
            target_color_range_rgb=primary_range,
            target_colors_rgb=exact_colors,
            target_color_ranges_rgb=color_ranges,
            background_color_rgb=[int(value) for value in background_color],
            color_tolerance=float(color_tolerance),
            replaced_pixel_count=replaced_pixel_count,
            replaced_pixel_ratio=replaced_pixel_ratio,
            axis_preserved_pixel_count=axis_preserved_pixel_count,
            target_matched_pixel_count=target_matched_pixel_count,
            mask_path=str(mask_path),
            roi_before_path=str(roi_before_path),
            roi_after_path=str(roi_after_path),
            masked_image_path=str(masked_image_path),
            summary_json_path=str(summary_json_path),
        )
        summary_json_path.write_text(
            json.dumps(
                {
                    "image_path": result.image_path,
                    "bbox_xyxy_norm": result.bbox_xyxy_norm,
                    "bbox_xyxy_pixel": result.bbox_xyxy_pixel,
                    "target_color_rgb": result.target_color_rgb,
                    "target_color_range_rgb": result.target_color_range_rgb,
                    "target_colors_rgb": result.target_colors_rgb,
                    "target_color_ranges_rgb": result.target_color_ranges_rgb,
                    "background_color_rgb": result.background_color_rgb,
                    "color_tolerance": result.color_tolerance,
                    "replaced_pixel_count": result.replaced_pixel_count,
                    "replaced_pixel_ratio": result.replaced_pixel_ratio,
                    "axis_preserved_pixel_count": result.axis_preserved_pixel_count,
                    "target_matched_pixel_count": result.target_matched_pixel_count,
                    "mask_path": result.mask_path,
                    "roi_before_path": result.roi_before_path,
                    "roi_after_path": result.roi_after_path,
                    "masked_image_path": result.masked_image_path,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        log_kv(
            self.logger,
            "legend_color_mask_tool_completed",
            image_path=result.image_path,
            mask_path=result.mask_path,
            replaced_pixel_count=result.replaced_pixel_count,
            replaced_pixel_ratio=result.replaced_pixel_ratio,
            axis_preserved_pixel_count=result.axis_preserved_pixel_count,
            target_matched_pixel_count=result.target_matched_pixel_count,
        )
        return result

    def run_keep_each_color(
        self,
        image_path: str,
        bbox_xyxy_norm: list[float],
        output_dir: str,
        label: str = "legend_keep_each",
        color_tolerance: float = 20.0,
        background_rgb: list[int] | None = None,
        target_color_rgb: list[int] | None = None,
        target_color_range_rgb: dict[str, list[int]] | None = None,
        target_colors_rgb: list[list[int]] | None = None,
        target_color_ranges_rgb: list[dict[str, list[int]]] | None = None,
        keep_axis: bool = True,
        axis_dark_luma_threshold: int = 120,
        axis_low_saturation_threshold: int = 22,
    ) -> LegendColorKeepEachResult:
        """Generate one output per target where only that target remains unmasked."""
        if color_tolerance < 0:
            raise ValueError("color_tolerance must be non-negative.")

        input_path = Path(image_path).resolve()
        if not input_path.exists():
            raise FileNotFoundError(f"Input image not found: {input_path}")

        bbox_norm = self._validate_bbox_xyxy_norm(bbox_xyxy_norm)
        all_exact_colors, all_color_ranges, _, _ = self._resolve_targets(
            target_color_rgb=target_color_rgb,
            target_color_range_rgb=target_color_range_rgb,
            target_colors_rgb=target_colors_rgb,
            target_color_ranges_rgb=target_color_ranges_rgb,
        )

        output_dir_path = Path(output_dir).resolve()
        output_dir_path.mkdir(parents=True, exist_ok=True)
        safe_label = self._sanitize_label(label)

        with Image.open(input_path).convert("RGB") as image:
            image_np = np.array(image)
        image_h, image_w = image_np.shape[:2]
        bbox_pixel = self._norm_to_pixel_bbox(bbox_norm, image_w, image_h)

        if background_rgb is None:
            resolved_background = self._estimate_background_color(image_np)
        else:
            resolved_background = self._validate_rgb(background_rgb, field_name="background_rgb")

        outputs: list[LegendColorKeepOneOutput] = []
        keep_index = 0

        for color_idx, keep_color in enumerate(all_exact_colors):
            keep_index += 1
            masked_colors = [c for idx, c in enumerate(all_exact_colors) if idx != color_idx]
            masked_ranges = list(all_color_ranges)
            keep_label = (
                f"{safe_label}_keep_rgb_{keep_index:02d}_"
                f"{keep_color[0]}_{keep_color[1]}_{keep_color[2]}"
            )
            result = self._run_keep_one_entry(
                image_path=str(input_path),
                bbox_xyxy_norm=bbox_norm,
                bbox_xyxy_pixel=bbox_pixel,
                output_dir=str(output_dir_path),
                label=keep_label,
                color_tolerance=float(color_tolerance),
                background_rgb=resolved_background,
                masked_target_colors_rgb=masked_colors,
                masked_target_color_ranges_rgb=masked_ranges,
                keep_axis=bool(keep_axis),
                axis_dark_luma_threshold=int(axis_dark_luma_threshold),
                axis_low_saturation_threshold=int(axis_low_saturation_threshold),
            )
            outputs.append(
                LegendColorKeepOneOutput(
                    keep_target_index=keep_index,
                    keep_target_type="rgb",
                    keep_color_rgb=[int(v) for v in keep_color],
                    keep_color_range_rgb=None,
                    masked_target_colors_rgb=[list(color) for color in masked_colors],
                    masked_target_color_ranges_rgb=[dict(color_range) for color_range in masked_ranges],
                    result=result,
                )
            )

        for range_idx, keep_range in enumerate(all_color_ranges):
            keep_index += 1
            masked_colors = list(all_exact_colors)
            masked_ranges = [r for idx, r in enumerate(all_color_ranges) if idx != range_idx]
            low = keep_range["low"]
            high = keep_range["high"]
            keep_label = (
                f"{safe_label}_keep_range_{keep_index:02d}_"
                f"{low[0]}_{low[1]}_{low[2]}_to_{high[0]}_{high[1]}_{high[2]}"
            )
            result = self._run_keep_one_entry(
                image_path=str(input_path),
                bbox_xyxy_norm=bbox_norm,
                bbox_xyxy_pixel=bbox_pixel,
                output_dir=str(output_dir_path),
                label=keep_label,
                color_tolerance=float(color_tolerance),
                background_rgb=resolved_background,
                masked_target_colors_rgb=masked_colors,
                masked_target_color_ranges_rgb=masked_ranges,
                keep_axis=bool(keep_axis),
                axis_dark_luma_threshold=int(axis_dark_luma_threshold),
                axis_low_saturation_threshold=int(axis_low_saturation_threshold),
            )
            outputs.append(
                LegendColorKeepOneOutput(
                    keep_target_index=keep_index,
                    keep_target_type="range",
                    keep_color_rgb=None,
                    keep_color_range_rgb={"low": list(low), "high": list(high)},
                    masked_target_colors_rgb=[list(color) for color in masked_colors],
                    masked_target_color_ranges_rgb=[dict(color_range) for color_range in masked_ranges],
                    result=result,
                )
            )

        batch_summary_path = output_dir_path / f"{safe_label}_keep_each_summary.json"
        batch_summary_payload = {
            "image_path": str(input_path),
            "bbox_xyxy_norm": [float(v) for v in bbox_norm],
            "bbox_xyxy_pixel": [int(v) for v in bbox_pixel],
            "output_count": len(outputs),
            "outputs": [
                {
                    "keep_target_index": item.keep_target_index,
                    "keep_target_type": item.keep_target_type,
                    "keep_color_rgb": item.keep_color_rgb,
                    "keep_color_range_rgb": item.keep_color_range_rgb,
                    "masked_target_colors_rgb": item.masked_target_colors_rgb,
                    "masked_target_color_ranges_rgb": item.masked_target_color_ranges_rgb,
                    "masked_image_path": item.result.masked_image_path,
                    "mask_path": item.result.mask_path,
                    "summary_json_path": item.result.summary_json_path,
                }
                for item in outputs
            ],
        }
        batch_summary_path.write_text(
            json.dumps(batch_summary_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        batch_result = LegendColorKeepEachResult(
            image_path=str(input_path),
            bbox_xyxy_norm=[float(v) for v in bbox_norm],
            bbox_xyxy_pixel=[int(v) for v in bbox_pixel],
            outputs=outputs,
            summary_json_path=str(batch_summary_path),
        )
        log_kv(
            self.logger,
            "legend_color_mask_tool_keep_each_completed",
            image_path=batch_result.image_path,
            output_count=len(batch_result.outputs),
            summary_json_path=batch_result.summary_json_path,
        )
        return batch_result

    def _validate_bbox_xyxy_norm(self, bbox_xyxy_norm: Sequence[float]) -> list[float]:
        """Validate strict normalized bbox input."""
        if len(bbox_xyxy_norm) != 4:
            raise ValueError("bbox_xyxy_norm must contain 4 float values.")
        try:
            x0, y0, x1, y1 = [float(value) for value in bbox_xyxy_norm]
        except (TypeError, ValueError) as exc:
            raise ValueError("bbox_xyxy_norm values must be numeric.") from exc
        if not (0.0 <= x0 <= 1.0 and 0.0 <= y0 <= 1.0 and 0.0 <= x1 <= 1.0 and 0.0 <= y1 <= 1.0):
            raise ValueError("bbox_xyxy_norm values must stay in [0, 1].")
        if x0 >= x1 or y0 >= y1:
            raise ValueError("bbox_xyxy_norm must satisfy x0 < x1 and y0 < y1.")
        return [x0, y0, x1, y1]

    def _run_keep_one_entry(
        self,
        image_path: str,
        bbox_xyxy_norm: list[float],
        bbox_xyxy_pixel: list[int],
        output_dir: str,
        label: str,
        color_tolerance: float,
        background_rgb: list[int],
        masked_target_colors_rgb: list[list[int]],
        masked_target_color_ranges_rgb: list[dict[str, list[int]]],
        keep_axis: bool,
        axis_dark_luma_threshold: int,
        axis_low_saturation_threshold: int,
    ) -> LegendColorMaskResult:
        """Run one keep-one pass by masking all provided non-kept targets."""
        if masked_target_colors_rgb or masked_target_color_ranges_rgb:
            first_color = masked_target_colors_rgb[0] if masked_target_colors_rgb else None
            rest_colors = masked_target_colors_rgb[1:] if len(masked_target_colors_rgb) > 1 else None
            first_range = masked_target_color_ranges_rgb[0] if masked_target_color_ranges_rgb else None
            rest_ranges = (
                masked_target_color_ranges_rgb[1:]
                if len(masked_target_color_ranges_rgb) > 1
                else None
            )
            return self.run(
                image_path=image_path,
                bbox_xyxy_norm=bbox_xyxy_norm,
                target_color_rgb=first_color,
                output_dir=output_dir,
                label=label,
                color_tolerance=float(color_tolerance),
                background_rgb=background_rgb,
                target_color_range_rgb=first_range,
                target_colors_rgb=rest_colors,
                target_color_ranges_rgb=rest_ranges,
                keep_axis=bool(keep_axis),
                axis_dark_luma_threshold=int(axis_dark_luma_threshold),
                axis_low_saturation_threshold=int(axis_low_saturation_threshold),
            )

        # No colors to mask in this branch (single-target keep case): emit pass-through artifacts.
        input_path = Path(image_path).resolve()
        with Image.open(input_path).convert("RGB") as image:
            image_np = np.array(image)

        x0, y0, x1, y1 = [int(v) for v in bbox_xyxy_pixel]
        roi_before = image_np[y0:y1, x0:x1].copy()
        roi_after = roi_before.copy()
        masked_image = image_np.copy()

        full_mask = np.zeros((image_np.shape[0], image_np.shape[1]), dtype=np.uint8)
        output_dir_path = Path(output_dir).resolve()
        output_dir_path.mkdir(parents=True, exist_ok=True)

        safe_label = self._sanitize_label(label)
        mask_path = output_dir_path / f"{safe_label}_mask.png"
        roi_before_path = output_dir_path / f"{safe_label}_roi_before.png"
        roi_after_path = output_dir_path / f"{safe_label}_roi_after.png"
        masked_image_path = output_dir_path / f"{safe_label}_masked_image.png"
        summary_json_path = output_dir_path / f"{safe_label}_summary.json"

        Image.fromarray(full_mask, mode="L").save(mask_path)
        Image.fromarray(roi_before, mode="RGB").save(roi_before_path)
        Image.fromarray(roi_after, mode="RGB").save(roi_after_path)
        Image.fromarray(masked_image, mode="RGB").save(masked_image_path)

        passthrough_result = LegendColorMaskResult(
            image_path=str(input_path),
            bbox_xyxy_norm=[float(v) for v in bbox_xyxy_norm],
            bbox_xyxy_pixel=[int(v) for v in bbox_xyxy_pixel],
            target_color_rgb=None,
            target_color_range_rgb=None,
            target_colors_rgb=[],
            target_color_ranges_rgb=[],
            background_color_rgb=[int(v) for v in background_rgb],
            color_tolerance=float(color_tolerance),
            replaced_pixel_count=0,
            replaced_pixel_ratio=0.0,
            axis_preserved_pixel_count=0,
            target_matched_pixel_count=0,
            mask_path=str(mask_path),
            roi_before_path=str(roi_before_path),
            roi_after_path=str(roi_after_path),
            masked_image_path=str(masked_image_path),
            summary_json_path=str(summary_json_path),
        )
        summary_json_path.write_text(
            json.dumps(
                {
                    "image_path": passthrough_result.image_path,
                    "bbox_xyxy_norm": passthrough_result.bbox_xyxy_norm,
                    "bbox_xyxy_pixel": passthrough_result.bbox_xyxy_pixel,
                    "target_color_rgb": passthrough_result.target_color_rgb,
                    "target_color_range_rgb": passthrough_result.target_color_range_rgb,
                    "target_colors_rgb": passthrough_result.target_colors_rgb,
                    "target_color_ranges_rgb": passthrough_result.target_color_ranges_rgb,
                    "background_color_rgb": passthrough_result.background_color_rgb,
                    "color_tolerance": passthrough_result.color_tolerance,
                    "replaced_pixel_count": passthrough_result.replaced_pixel_count,
                    "replaced_pixel_ratio": passthrough_result.replaced_pixel_ratio,
                    "axis_preserved_pixel_count": passthrough_result.axis_preserved_pixel_count,
                    "target_matched_pixel_count": passthrough_result.target_matched_pixel_count,
                    "mask_path": passthrough_result.mask_path,
                    "roi_before_path": passthrough_result.roi_before_path,
                    "roi_after_path": passthrough_result.roi_after_path,
                    "masked_image_path": passthrough_result.masked_image_path,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return passthrough_result

    def _validate_rgb(self, value: Sequence[int], field_name: str) -> list[int]:
        """Validate RGB triplets in [0, 255]."""
        if len(value) != 3:
            raise ValueError(f"{field_name} must contain 3 values.")
        rgb: list[int] = []
        for channel in value:
            if not isinstance(channel, (int, float)):
                raise ValueError(f"{field_name} must contain numeric values.")
            channel_int = int(round(float(channel)))
            if channel_int < 0 or channel_int > 255:
                raise ValueError(f"{field_name} values must stay in [0, 255].")
            rgb.append(channel_int)
        return rgb

    def _validate_color_range(
        self,
        target_color_range_rgb: dict[str, list[int]] | None,
    ) -> dict[str, list[int]] | None:
        """Validate optional RGB range dict with inclusive low/high bounds."""
        if target_color_range_rgb is None:
            return None
        if not isinstance(target_color_range_rgb, dict):
            raise ValueError("target_color_range_rgb must be a dict with keys 'low' and 'high'.")
        if "low" not in target_color_range_rgb or "high" not in target_color_range_rgb:
            raise ValueError("target_color_range_rgb must include both 'low' and 'high'.")
        low = self._validate_rgb(target_color_range_rgb["low"], field_name="target_color_range_rgb.low")
        high = self._validate_rgb(
            target_color_range_rgb["high"],
            field_name="target_color_range_rgb.high",
        )
        for idx, (l_val, h_val) in enumerate(zip(low, high)):
            if l_val > h_val:
                raise ValueError(
                    f"target_color_range_rgb has invalid bounds at channel {idx}: low > high."
                )
        return {"low": low, "high": high}

    def _resolve_targets(
        self,
        target_color_rgb: list[int] | None,
        target_color_range_rgb: dict[str, list[int]] | None,
        target_colors_rgb: list[list[int]] | None,
        target_color_ranges_rgb: list[dict[str, list[int]]] | None,
    ) -> tuple[list[list[int]], list[dict[str, list[int]]], list[int] | None, dict[str, list[int]] | None]:
        """Normalize single and multi-target inputs into lists."""
        exact_colors: list[list[int]] = []
        color_ranges: list[dict[str, list[int]]] = []

        primary_color: list[int] | None = None
        if target_color_rgb is not None:
            primary_color = self._validate_rgb(target_color_rgb, field_name="target_color_rgb")
            exact_colors.append(primary_color)

        primary_range = self._validate_color_range(target_color_range_rgb)
        if primary_range is not None:
            color_ranges.append(primary_range)

        if target_colors_rgb is not None:
            for idx, color in enumerate(target_colors_rgb):
                validated = self._validate_rgb(color, field_name=f"target_colors_rgb[{idx}]")
                exact_colors.append(validated)

        if target_color_ranges_rgb is not None:
            for idx, color_range in enumerate(target_color_ranges_rgb):
                validated = self._validate_color_range(color_range)
                if validated is None:
                    raise ValueError(f"target_color_ranges_rgb[{idx}] must not be null.")
                color_ranges.append(validated)

        if not exact_colors and not color_ranges:
            raise ValueError(
                "At least one target must be provided via target_color_rgb/target_colors_rgb "
                "or target_color_range_rgb/target_color_ranges_rgb."
            )

        return exact_colors, color_ranges, primary_color, primary_range

    def _build_target_match_mask(
        self,
        roi_before: np.ndarray,
        target_colors_rgb: Sequence[Sequence[int]],
        color_tolerance: float,
        target_color_ranges_rgb: Sequence[dict[str, list[int]]],
    ) -> np.ndarray:
        """Build a target-match mask from multiple exact colors and RGB ranges."""
        match_mask = np.zeros(roi_before.shape[:2], dtype=bool)

        for color_range in target_color_ranges_rgb:
            low = np.array(color_range["low"], dtype=np.uint8)
            high = np.array(color_range["high"], dtype=np.uint8)
            match_mask |= np.all((roi_before >= low) & (roi_before <= high), axis=2)

        if target_colors_rgb:
            roi_lab = np.array(Image.fromarray(roi_before, mode="RGB").convert("LAB"), dtype=np.float32)
            for target_color_rgb in target_colors_rgb:
                target_patch = np.array([[target_color_rgb]], dtype=np.uint8)
                target_lab = np.array(
                    Image.fromarray(target_patch, mode="RGB").convert("LAB"),
                    dtype=np.float32,
                )[0, 0]
                dist = np.linalg.norm(roi_lab - target_lab, axis=2)
                match_mask |= dist <= float(color_tolerance)

        return match_mask

    def _build_axis_keep_mask(
        self,
        roi_before: np.ndarray,
        axis_dark_luma_threshold: int,
        axis_low_saturation_threshold: int,
    ) -> np.ndarray:
        """Preserve axis-like pixels: dark and low-saturation grayscale structures."""
        roi_float = roi_before.astype(np.float32)
        channel_max = roi_float.max(axis=2)
        channel_min = roi_float.min(axis=2)
        channel_mean = roi_float.mean(axis=2)
        saturation_like = channel_max - channel_min
        dark_mask = channel_mean <= float(axis_dark_luma_threshold)
        low_sat_mask = saturation_like <= float(axis_low_saturation_threshold)
        return dark_mask & low_sat_mask

    def _norm_to_pixel_bbox(
        self,
        bbox_xyxy_norm: Sequence[float],
        width: int,
        height: int,
    ) -> list[int]:
        """Convert normalized bbox to clipped pixel bbox."""
        x0 = int(np.floor(float(bbox_xyxy_norm[0]) * width))
        y0 = int(np.floor(float(bbox_xyxy_norm[1]) * height))
        x1 = int(np.ceil(float(bbox_xyxy_norm[2]) * width))
        y1 = int(np.ceil(float(bbox_xyxy_norm[3]) * height))

        x0 = max(0, min(width - 1, x0))
        y0 = max(0, min(height - 1, y0))
        x1 = max(1, min(width, x1))
        y1 = max(1, min(height, y1))
        if x0 >= x1 or y0 >= y1:
            raise ValueError("Normalized bbox resolved to an empty pixel bbox.")
        return [x0, y0, x1, y1]

    def _estimate_background_color(self, image_rgb: np.ndarray) -> list[int]:
        """Estimate chart background preferring light low-chroma colors."""
        pixels = image_rgb.reshape(-1, 3)
        if pixels.shape[0] > 800_000:
            sample_idx = np.linspace(0, pixels.shape[0] - 1, num=800_000, dtype=np.int64)
            pixels = pixels[sample_idx]

        pixels_f = pixels.astype(np.float32)
        luma = pixels_f.mean(axis=1)
        chroma = pixels_f.max(axis=1) - pixels_f.min(axis=1)
        candidate_mask = (luma >= 180.0) & (chroma <= 14.0)
        candidate_pixels = pixels[candidate_mask] if np.any(candidate_mask) else pixels

        colors, counts = np.unique(candidate_pixels, axis=0, return_counts=True)
        dominant = colors[int(np.argmax(counts))]
        return [int(value) for value in dominant.tolist()]

    def _sanitize_label(self, label: str) -> str:
        """Create filesystem-safe artifact label."""
        sanitized = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in label)
        return sanitized or "legend_mask"
