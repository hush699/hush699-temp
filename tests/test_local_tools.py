"""Tests for local axis/color/verify tool implementations."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from src.tools.axis_tool import AxisTool
from src.tools.color_tool import ColorTool
from src.tools.verify_tool import VerifyTool


class LocalToolsTest(unittest.TestCase):
    """Validate local tool behavior without upstream bridge."""

    def test_color_tool_extracts_mask_colors(self) -> None:
        """Color tool should compute dominant/mean color from masked region."""
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "img.png"
            mask_path = Path(temp_dir) / "mask.png"
            image = np.zeros((20, 20, 3), dtype=np.uint8)
            image[5:15, 5:15, :] = np.array([96, 128, 32], dtype=np.uint8)
            mask = np.zeros((20, 20), dtype=np.uint8)
            mask[5:15, 5:15] = 255
            Image.fromarray(image).save(image_path)
            Image.fromarray(mask).save(mask_path)

            result = ColorTool().run(str(image_path), str(mask_path))
            self.assertEqual(result["sample_pixel_count"], 100)
            self.assertEqual(result["dominant_color_rgb"], [96, 128, 32])

    def test_verify_tool_returns_ready_when_mask_matches_box(self) -> None:
        """Verify tool should accept masks that align with current bbox."""
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "img.png"
            mask_path = Path(temp_dir) / "seg_mask.png"
            overlay_path = Path(temp_dir) / "overlay.png"
            image = np.full((40, 40, 3), 255, dtype=np.uint8)
            mask = np.zeros((40, 40), dtype=np.uint8)
            mask[10:30, 10:30] = 255
            Image.fromarray(image).save(image_path)
            Image.fromarray(mask).save(mask_path)
            Image.fromarray(image).save(overlay_path)

            result = VerifyTool().run(
                image_path=str(image_path),
                target_description="test region",
                current_box_xyxy_norm=[0.25, 0.25, 0.75, 0.75],
                mask_path=str(mask_path),
                overlay_path=str(overlay_path),
                context={},
            )
            self.assertTrue(result["ready_for_next_step"])
            self.assertFalse(result["needs_refinement"])
            self.assertEqual(len(result["refined_box_xyxy_norm"]), 4)

    def test_axis_tool_reads_ticks_from_ocr_history(self) -> None:
        """Axis tool should parse visible ticks from OCR tool history payload."""
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "img.png"
            ocr_path = Path(temp_dir) / "tool_bbox_ocr.json"
            output_dir = Path(temp_dir) / "axis"
            image = np.full((100, 100, 3), 255, dtype=np.uint8)
            Image.fromarray(image).save(image_path)
            ocr_payload = {
                "detections": [
                    {
                        "label": "ylabel",
                        "ocr_text": "20",
                        "box_xyxy_pixel": {"left": 5, "top": 70, "right": 20, "bottom": 80},
                    },
                    {
                        "label": "ylabel",
                        "ocr_text": "30",
                        "box_xyxy_pixel": {"left": 5, "top": 50, "right": 20, "bottom": 60},
                    },
                    {
                        "label": "ylabel",
                        "ocr_text": "40",
                        "box_xyxy_pixel": {"left": 5, "top": 30, "right": 20, "bottom": 40},
                    },
                ]
            }
            ocr_path.write_text(json.dumps(ocr_payload, ensure_ascii=False), encoding="utf-8")

            result = AxisTool().run(
                image_path=str(image_path),
                axis="y",
                output_dir=str(output_dir),
                ocr_tool_history_path=str(ocr_path),
            )
            self.assertEqual(result["visible_ticks"], [20.0, 30.0, 40.0])
            self.assertTrue(result["axis_focus_path"])

    def test_axis_tool_reads_nested_ocr_text_from_items(self) -> None:
        """Axis tool should parse ticks when OCR text is nested under item.ocr.text."""
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "img.png"
            ocr_path = Path(temp_dir) / "tool_bbox_ocr.json"
            image = np.full((100, 100, 3), 255, dtype=np.uint8)
            Image.fromarray(image).save(image_path)
            ocr_payload = {
                "items": [
                    {
                        "label": "ylabel",
                        "box": [0.01, 0.70, 0.03, 0.80],
                        "pixel_box": {"left": 5, "top": 70, "right": 20, "bottom": 80},
                        "ocr": {"text": "20"},
                    },
                    {
                        "label": "ylabel",
                        "box": [0.01, 0.50, 0.03, 0.60],
                        "pixel_box": {"left": 5, "top": 50, "right": 20, "bottom": 60},
                        "ocr": {"text": "@ 30"},
                    },
                ]
            }
            ocr_path.write_text(json.dumps(ocr_payload, ensure_ascii=False), encoding="utf-8")

            result = AxisTool().run(
                image_path=str(image_path),
                axis="y",
                output_dir=None,
                ocr_tool_history_path=str(ocr_path),
            )
            self.assertEqual(result["visible_ticks"], [20.0, 30.0])

    def test_axis_tool_draws_probe_guides_for_requested_values(self) -> None:
        """Axis tool should create guided crop and probe points when probe values are provided."""
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "img.png"
            ocr_path = Path(temp_dir) / "tool_bbox_ocr.json"
            output_dir = Path(temp_dir) / "axis"
            image = np.full((120, 120, 3), 255, dtype=np.uint8)
            Image.fromarray(image).save(image_path)
            ocr_payload = {
                "detections": [
                    {
                        "label": "ylabel",
                        "ocr_text": "20",
                        "box_xyxy_pixel": {"left": 8, "top": 90, "right": 22, "bottom": 100},
                    },
                    {
                        "label": "ylabel",
                        "ocr_text": "30",
                        "box_xyxy_pixel": {"left": 8, "top": 65, "right": 22, "bottom": 75},
                    },
                    {
                        "label": "ylabel",
                        "ocr_text": "40",
                        "box_xyxy_pixel": {"left": 8, "top": 40, "right": 22, "bottom": 50},
                    },
                ]
            }
            ocr_path.write_text(json.dumps(ocr_payload, ensure_ascii=False), encoding="utf-8")

            result = AxisTool().run(
                image_path=str(image_path),
                axis="y",
                probe_values=[18.0, 35.0],
                output_dir=str(output_dir),
                ocr_tool_history_path=str(ocr_path),
            )
            self.assertEqual(result["visible_ticks"], [20.0, 30.0, 40.0])
            self.assertEqual(len(result["probe_points"]), 2)
            self.assertTrue(result["axis_focus_guided_path"])
            focus_image = Image.open(result["axis_focus_path"]).convert("RGB")
            self.assertEqual(focus_image.size[1], 120)


if __name__ == "__main__":
    unittest.main()
