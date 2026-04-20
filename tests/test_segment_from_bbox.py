"""Tests for single-bbox SAM segmentation tool."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from src.tools.segment_from_bbox import SegmentFromBboxTool


class _FakeSamModel:
    """Minimal fake SAM model with torch-like `to(...)` API."""

    def to(self, device: str) -> "_FakeSamModel":
        """Return self for fake device transfer."""
        return self


class _FakePredictor:
    """Predictor stub emitting deterministic masks."""

    def __init__(self, model: _FakeSamModel) -> None:
        """Initialize with fake model."""
        self.model = model
        self.image_shape = (0, 0)

    def set_image(self, image_np: np.ndarray) -> None:
        """Store image shape for later mask creation."""
        self.image_shape = image_np.shape[:2]

    def predict(self, box: np.ndarray, multimask_output: bool = True) -> tuple:
        """Return 3 candidate masks with fixed scores."""
        height, width = self.image_shape
        x0, y0, x1, y1 = box[0].tolist()
        mask = np.zeros((height, width), dtype=bool)
        mask[y0:y1, x0:x1] = True
        masks = np.stack([mask, mask, mask], axis=0)
        scores = np.array([0.1, 0.9, 0.3], dtype=float)
        logits = np.zeros_like(masks, dtype=float)
        return masks, scores, logits


class SegmentFromBboxToolTest(unittest.TestCase):
    """Verify output artifacts for single-bbox segmentation."""

    def test_run_writes_expected_artifacts(self) -> None:
        """Tool should save mask/crop/masked-crop/overlay/json outputs."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            image_path = temp / "chart.png"
            output_dir = temp / "tool_history" / "segment"
            checkpoint = temp / "sam_vit_b_01ec64.pth"
            checkpoint.write_bytes(b"fake-checkpoint")
            Image.new("RGB", (120, 90), color=(255, 255, 255)).save(image_path)

            tool = SegmentFromBboxTool(checkpoint_path=checkpoint)
            with patch(
                "src.tools.segment_from_bbox.sam_model_registry",
                {"vit_b": lambda checkpoint: _FakeSamModel()},
            ), patch("src.tools.segment_from_bbox.SamPredictor", _FakePredictor):
                result = tool.run(
                    image_path=str(image_path),
                    bbox_xyxy_norm=[0.1, 0.2, 0.4, 0.6],
                    output_dir=str(output_dir),
                )

            self.assertTrue(Path(result.mask_path).exists())
            self.assertTrue(Path(result.bbox_crop_path).exists())
            self.assertTrue(Path(result.masked_crop_path).exists())
            self.assertTrue(Path(result.overlay_path).exists())
            self.assertTrue(Path(result.summary_json_path).exists())
            self.assertEqual(result.input_box_xyxy_norm, [0.1, 0.2, 0.4, 0.6])
            self.assertGreater(result.mask_area_pixels, 0)

    def test_run_rejects_invalid_bbox(self) -> None:
        """Tool should fail for malformed bbox vectors."""
        tool = SegmentFromBboxTool(checkpoint_path="missing_sam_checkpoint.pth")
        with self.assertRaises(ValueError):
            tool.run(
                image_path="chart.png",
                bbox_xyxy_norm=[0.1, 0.2, 0.3],
                output_dir="segment_out",
            )


if __name__ == "__main__":
    unittest.main()

