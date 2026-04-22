"""Local segmentation verification tool."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from src.execution.logging_utils import get_logger, log_kv


class VerifyTool:
    """Verify segmented target usability and propose refined bbox when needed."""

    def __init__(self) -> None:
        """Initialize tool logger."""
        self.logger = get_logger(__name__)

    def run(
        self,
        image_path: str,
        target_description: str,
        current_box_xyxy_norm: list[float],
        mask_path: str,
        overlay_path: str,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Evaluate mask usability and return local verification result."""
        refined_box = self._normalize_box(current_box_xyxy_norm)
        ready_for_next_step = False
        needs_refinement = True
        confidence = 0.1
        reason = "mask_not_found"
        notes = "mask file is missing"
        isolated_crop_path = ""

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
                confidence = 0.9 if ready_for_next_step else 0.35
                reason = "mask_usable_for_next_step" if ready_for_next_step else "mask_bbox_mismatch"
                notes = (
                    "mask overlaps current bbox and is usable"
                    if ready_for_next_step
                    else "mask suggests different target region; refine bbox"
                )
                isolated_crop_path = self._build_isolated_crop(image_file, mask_file)
            else:
                reason = "mask_empty"
                notes = "segmentation mask has no foreground pixels"

        result = {
            "ready_for_next_step": ready_for_next_step,
            "needs_refinement": needs_refinement,
            "confidence": confidence,
            "reason": reason,
            "refined_box_xyxy_norm": refined_box,
            "notes": notes,
            "is_match": ready_for_next_step,
            "target_description": target_description,
            "isolated_crop_path": isolated_crop_path,
            "image_path": image_path,
            "mask_path": mask_path,
            "overlay_path": overlay_path,
            "context": context or {},
        }
        log_kv(
            self.logger,
            "verify_tool_completed",
            image_path=image_path,
            ready_for_next_step=bool(result.get("ready_for_next_step", False)),
            needs_refinement=bool(result.get("needs_refinement", False)),
        )
        return result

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
