"""Local mask-color extraction tool."""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image

from src.execution.logging_utils import get_logger, log_kv


class ColorTool:
    """Extract dominant and mean color from a masked region."""

    def __init__(self) -> None:
        """Initialize tool logger."""
        self.logger = get_logger(__name__)

    def run(
        self,
        image_path: str,
        mask_path: str,
        mode: str = "dominant_and_mean",
    ) -> dict[str, Any]:
        """Compute masked-region color summary and return structured output."""
        image = np.array(Image.open(image_path).convert("RGB"))
        mask = np.array(Image.open(mask_path).convert("L"))
        selected = image[mask > 0]
        sample_pixel_count = int(selected.shape[0])
        dominant_color_rgb: list[int] | None = None
        mean_color_rgb: list[float] | None = None
        if sample_pixel_count > 0:
            unique, counts = np.unique(selected, axis=0, return_counts=True)
            dominant_color_rgb = [int(value) for value in unique[int(np.argmax(counts))].tolist()]
            mean_color_rgb = [float(value) for value in selected.mean(axis=0).tolist()]
        result = {
            "image_path": image_path,
            "mask_path": mask_path,
            "mode": mode,
            "sample_pixel_count": sample_pixel_count,
            "dominant_color_rgb": dominant_color_rgb,
            "mean_color_rgb": mean_color_rgb,
        }
        log_kv(
            self.logger,
            "color_tool_completed",
            image_path=image_path,
            mask_path=mask_path,
        )
        return result
