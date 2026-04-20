"""Nemotron-based chart element bbox detection tool."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List

from src.execution.logging_utils import get_logger, log_kv


@dataclass(slots=True)
class NemotronDetection:
    """Single detected chart element with normalized bbox."""

    label: str
    score: float
    box: List[float]


@dataclass(slots=True)
class NemotronBBoxResult:
    """Structured output from Nemotron chart-element detection."""

    input_image_path: str
    detector: str
    device: str
    detections: List[NemotronDetection] = field(default_factory=list)


class NemotronBBoxTool:
    """Run local chart-element detection and return structured bbox detections."""

    def __init__(self, nvidia_chart_root: str | Path | None = None) -> None:
        """Initialize the tool with optional compatibility arg for legacy callers."""
        self.logger = get_logger(__name__)
        self.nvidia_chart_root = Path(nvidia_chart_root) if nvidia_chart_root else None

    def run(self, image_path: str) -> NemotronBBoxResult:
        """Detect chart element bboxes from a single PNG image."""
        input_path = Path(image_path).resolve()
        if not input_path.exists():
            raise FileNotFoundError(f"Input image not found: {input_path}")
        if input_path.suffix.lower() != ".png":
            raise ValueError(f"NemotronBBoxTool expects PNG input, got: {input_path}")

        model, postprocess_fn, preds = self._load_runtime_and_predict(str(input_path))
        boxes, labels, scores = postprocess_fn(preds, model.threshold, model.labels)
        detections = []
        for label, box, score in zip(labels, boxes, scores):
            detections.append(
                NemotronDetection(
                    label=str(model.labels[int(label)]),
                    score=float(score),
                    box=[float(value) for value in box.tolist()],
                )
            )

        result = NemotronBBoxResult(
            input_image_path=str(input_path),
            detector="nvidia/nemotron-graphic-elements-v1",
            device=str(model.device),
            detections=detections,
        )
        log_kv(
            self.logger,
            "nemotron_bbox_tool_completed",
            image_path=str(input_path),
            detection_count=len(detections),
            device=result.device,
        )
        return result

    def _load_runtime_and_predict(self, image_path: str) -> tuple[object, object, object]:
        """Load bundled Nemotron runtime dependencies and run a single-image forward pass."""
        try:
            import numpy as np
            import torch
            from PIL import Image
            from src.tools.nemotron_graphic_elements_v1.model import define_model
            from src.tools.nemotron_graphic_elements_v1.utils import (
                postprocess_preds_graphic_element,
            )
        except Exception as exc:  # pragma: no cover - dependency/runtime specific
            raise RuntimeError(
                "Failed to import Nemotron runtime dependencies. "
                "Ensure torch, torchvision, pillow, and numpy are available."
            ) from exc

        image = Image.open(image_path).convert("RGB")
        image_np = np.array(image)
        model = define_model("graphic_element_v1", verbose=False)
        with torch.inference_mode():
            x = model.preprocess(image_np)
            preds = model(x, image_np.shape)[0]

        return model, postprocess_preds_graphic_element, preds
