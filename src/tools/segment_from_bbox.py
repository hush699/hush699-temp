"""SAM segmentation tool for a single bbox prompt on one image."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageColor, ImageDraw

from src.execution.logging_utils import get_logger, log_kv
from src.tools.segment_anything_vendor.segment_anything import SamPredictor, sam_model_registry


@dataclass(slots=True)
class SegmentFromBboxResult:
    """Structured result for one bbox-prompted segmentation run."""

    image: str
    model_type: str
    checkpoint: str
    device: str
    input_box_xyxy_norm: list[float]
    input_box_xyxy_pixel: list[int]
    sam_mask_score: float
    mask_area_pixels: int
    mask_bbox_pixel: dict[str, int] | None
    mask_path: str
    bbox_crop_path: str
    masked_crop_path: str
    overlay_path: str
    summary_json_path: str


class SegmentFromBboxTool:
    """Generate mask/crop artifacts from one bbox prompt using SAM."""

    def __init__(
        self,
        checkpoint_path: str | Path | None = None,
        model_type: str = "vit_b",
    ) -> None:
        """Initialize SAM tool configuration."""
        default_checkpoint = Path("src/tools/sam_checkpoints/sam_vit_b_01ec64.pth")
        self.checkpoint_path = Path(checkpoint_path or default_checkpoint).resolve()
        self.model_type = model_type
        self.logger = get_logger(__name__)

    def run(
        self,
        image_path: str,
        bbox_xyxy_norm: list[float],
        output_dir: str,
        label: str = "segment",
    ) -> SegmentFromBboxResult:
        """Run SAM for one normalized bbox and persist segmentation artifacts."""
        if len(bbox_xyxy_norm) != 4:
            raise ValueError("bbox_xyxy_norm must contain 4 normalized xyxy values.")
        image_path_obj = Path(image_path).resolve()
        if not image_path_obj.exists():
            raise FileNotFoundError(f"Input image not found: {image_path_obj}")
        if not self.checkpoint_path.exists():
            raise FileNotFoundError(f"SAM checkpoint not found: {self.checkpoint_path}")

        output_dir_obj = Path(output_dir).resolve()
        output_dir_obj.mkdir(parents=True, exist_ok=True)
        self._configure_runtime_dirs(output_dir_obj)

        image = Image.open(image_path_obj).convert("RGB")
        image_np = np.array(image)
        width, height = image.size
        box_px = self._norm_to_pixel_box(bbox_xyxy_norm, width, height)

        model = sam_model_registry[self.model_type](checkpoint=str(self.checkpoint_path))
        device = "cuda" if torch.cuda.is_available() else "cpu"
        model.to(device=device)
        predictor = SamPredictor(model)
        predictor.set_image(image_np)
        masks, scores, _ = predictor.predict(box=box_px[None, :], multimask_output=True)
        best_idx = int(np.argmax(scores))
        best_mask = masks[best_idx]
        best_score = float(scores[best_idx])

        safe_label = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in label) or "segment"
        mask_path = output_dir_obj / f"{safe_label}_mask.png"
        bbox_crop_path = output_dir_obj / f"{safe_label}_bbox_crop.png"
        masked_crop_path = output_dir_obj / f"{safe_label}_masked_crop.png"
        overlay_path = output_dir_obj / f"{safe_label}_overlay.png"
        summary_path = output_dir_obj / f"{safe_label}_from_bbox.json"

        Image.fromarray((best_mask.astype(np.uint8) * 255)).save(mask_path)
        self._render_overlay(image, best_mask, box_px, safe_label).save(overlay_path)

        x0, y0, x1, y1 = [int(v) for v in box_px.tolist()]
        bbox_crop = image.crop((x0, y0, x1, y1))
        bbox_crop.save(bbox_crop_path)

        crop_mask = best_mask[y0:y1, x0:x1]
        crop_rgb = np.array(bbox_crop)
        if crop_mask.size:
            crop_rgb[~crop_mask] = 0
        Image.fromarray(crop_rgb).save(masked_crop_path)

        ys, xs = np.where(best_mask)
        mask_bbox = None
        if len(xs) and len(ys):
            mask_bbox = {
                "x0": int(xs.min()),
                "y0": int(ys.min()),
                "x1": int(xs.max()),
                "y1": int(ys.max()),
            }

        result = SegmentFromBboxResult(
            image=str(image_path_obj),
            model_type=self.model_type,
            checkpoint=str(self.checkpoint_path),
            device=device,
            input_box_xyxy_norm=[float(v) for v in bbox_xyxy_norm],
            input_box_xyxy_pixel=[int(v) for v in box_px.tolist()],
            sam_mask_score=best_score,
            mask_area_pixels=int(best_mask.sum()),
            mask_bbox_pixel=mask_bbox,
            mask_path=str(mask_path),
            bbox_crop_path=str(bbox_crop_path),
            masked_crop_path=str(masked_crop_path),
            overlay_path=str(overlay_path),
            summary_json_path=str(summary_path),
        )
        summary_path.write_text(
            json.dumps(
                {
                    "image": result.image,
                    "model_type": result.model_type,
                    "checkpoint": result.checkpoint,
                    "device": result.device,
                    "input_box_xyxy_norm": result.input_box_xyxy_norm,
                    "input_box_xyxy_pixel": result.input_box_xyxy_pixel,
                    "sam_mask_score": result.sam_mask_score,
                    "mask_area_pixels": result.mask_area_pixels,
                    "mask_bbox_pixel": result.mask_bbox_pixel,
                    "mask_path": result.mask_path,
                    "bbox_crop_path": result.bbox_crop_path,
                    "masked_crop_path": result.masked_crop_path,
                    "overlay_path": result.overlay_path,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        log_kv(
            self.logger,
            "segment_from_bbox_completed",
            image=result.image,
            output_dir=str(output_dir_obj),
            summary_json_path=result.summary_json_path,
            mask_area_pixels=result.mask_area_pixels,
        )
        return result

    def _configure_runtime_dirs(self, output_dir: Path) -> None:
        """Set temporary/cache paths under the requested output directory."""
        tmp_dir = output_dir / ".tmp"
        cache_dir = output_dir / ".cache" / "torch"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        cache_dir.mkdir(parents=True, exist_ok=True)
        os.environ["TMP"] = str(tmp_dir)
        os.environ["TEMP"] = str(tmp_dir)
        os.environ["TMPDIR"] = str(tmp_dir)
        os.environ["TORCHINDUCTOR_CACHE_DIR"] = str(cache_dir / "inductor")

    def _norm_to_pixel_box(self, box: list[float], width: int, height: int) -> np.ndarray:
        """Convert normalized xyxy box into integer pixel xyxy."""
        x0, y0, x1, y1 = box
        return np.array(
            [
                max(0, min(width - 1, int(round(x0 * width)))),
                max(0, min(height - 1, int(round(y0 * height)))),
                max(1, min(width, int(round(x1 * width)))),
                max(1, min(height, int(round(y1 * height)))),
            ],
            dtype=np.int32,
        )

    def _render_overlay(
        self,
        image: Image.Image,
        mask: np.ndarray,
        box_xyxy: np.ndarray,
        label: str,
    ) -> Image.Image:
        """Render a semi-transparent mask overlay with bbox and text label."""
        base = image.convert("RGBA")
        overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
        color_rgb = ImageColor.getrgb("#00FF66")
        mask_img = Image.fromarray((mask.astype(np.uint8) * 110))
        overlay.paste((*color_rgb, 180), mask=mask_img)
        combined = Image.alpha_composite(base, overlay)
        draw = ImageDraw.Draw(combined)
        x0, y0, x1, y1 = [int(v) for v in box_xyxy.tolist()]
        draw.rectangle((x0, y0, x1, y1), outline=color_rgb, width=3)
        draw.text((x0, max(0, y0 - 14)), label, fill=color_rgb)
        return combined.convert("RGB")

