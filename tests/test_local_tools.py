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
from src.schemas.model import ImageContentPart, ModelResponse, TextContentPart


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
            self.assertFalse(result["quantization_enabled"])
            self.assertEqual(result["quantize_bin_size"], 16)
            self.assertEqual(result["unique_color_count"], 1)
            self.assertEqual(result["color_distribution_hex"][0]["hex"], "#608020")
            self.assertAlmostEqual(result["color_distribution_hex"][0]["ratio"], 1.0, places=6)

    def test_color_tool_quantize_merges_near_colors(self) -> None:
        """Quantized mode should merge near-similar colors into fewer bins."""
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "img.png"
            mask_path = Path(temp_dir) / "mask.png"
            image = np.zeros((20, 20, 3), dtype=np.uint8)
            image[5:15, 5:10, :] = np.array([8, 8, 120], dtype=np.uint8)
            image[5:15, 10:15, :] = np.array([12, 12, 124], dtype=np.uint8)
            mask = np.zeros((20, 20), dtype=np.uint8)
            mask[5:15, 5:15] = 255
            Image.fromarray(image).save(image_path)
            Image.fromarray(mask).save(mask_path)

            result = ColorTool().run(
                str(image_path),
                str(mask_path),
                mode="distribution_ratio_quantized",
                quantize=True,
                quantize_bin_size=16,
            )
            self.assertTrue(result["quantization_enabled"])
            self.assertEqual(result["unique_color_count"], 1)
            self.assertEqual(result["color_distribution_hex"][0]["hex"], "#080878")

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

    def test_axis_tool_x_focus_keeps_full_width_and_crops_height(self) -> None:
        """X-axis focus crop should preserve horizontal range and crop vertically."""
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "img.png"
            ocr_path = Path(temp_dir) / "tool_bbox_ocr.json"
            output_dir = Path(temp_dir) / "axis"
            image = np.full((160, 240, 3), 255, dtype=np.uint8)
            Image.fromarray(image).save(image_path)
            ocr_payload = {
                "detections": [
                    {
                        "label": "xlabel",
                        "ocr_text": "20",
                        "box_xyxy_pixel": {"left": 70, "top": 130, "right": 90, "bottom": 145},
                    },
                    {
                        "label": "xlabel",
                        "ocr_text": "40",
                        "box_xyxy_pixel": {"left": 150, "top": 130, "right": 170, "bottom": 145},
                    },
                ]
            }
            ocr_path.write_text(json.dumps(ocr_payload, ensure_ascii=False), encoding="utf-8")

            result = AxisTool().run(
                image_path=str(image_path),
                axis="x",
                probe_values=[0.0, 20.0, 40.0, 60.0],
                output_dir=str(output_dir),
                ocr_tool_history_path=str(ocr_path),
            )

            focus_image = Image.open(result["axis_focus_path"]).convert("RGB")
            self.assertEqual(focus_image.size[0], 240)
            self.assertLess(focus_image.size[1], 160)
            self.assertEqual(result["probe_points"][0]["relation_to_visible_ticks"], "left_of_lowest_visible_tick")
            self.assertEqual(result["probe_points"][-1]["relation_to_visible_ticks"], "right_of_highest_visible_tick")

    def test_verify_model_judge_uses_overlay_only(self) -> None:
        """Verify model input should include only overlay image, not bbox crop."""
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "img.png"
            mask_path = Path(temp_dir) / "marker_mask.png"
            overlay_path = Path(temp_dir) / "marker_overlay.png"
            bbox_crop_path = Path(temp_dir) / "marker_bbox_crop.png"
            image = np.full((40, 40, 3), 255, dtype=np.uint8)
            mask = np.zeros((40, 40), dtype=np.uint8)
            mask[12:28, 12:28] = 255
            Image.fromarray(image).save(image_path)
            Image.fromarray(mask).save(mask_path)
            Image.fromarray(image).save(overlay_path)
            Image.fromarray(image).save(bbox_crop_path)

            class _CaptureModelClient:
                def __init__(self) -> None:
                    self.last_request = None

                def generate(self, request):  # type: ignore[no-untyped-def]
                    self.last_request = request
                    return ModelResponse(
                        model_name="fake",
                        content=json.dumps(
                            {
                                "is_match": True,
                                "confidence": 0.9,
                                "reason": "ok",
                                "refined_box_xyxy_norm": [0.25, 0.25, 0.75, 0.75],
                                "notes": "ok",
                            }
                        ),
                    )

            verify = VerifyTool()
            capture_client = _CaptureModelClient()
            verify.model_client = capture_client  # type: ignore[assignment]
            verify.model_name = "fake-model"
            verify.temperature = 0.0
            verify._model_runtime_initialized = True
            verify._model_enabled = True

            result = verify.run(
                image_path=str(image_path),
                target_description="test marker",
                current_box_xyxy_norm=[0.25, 0.25, 0.75, 0.75],
                mask_path=str(mask_path),
                overlay_path=str(overlay_path),
                context={
                    "use_model_judge": True,
                    "bbox_crop_path": str(bbox_crop_path),
                    "goal": "Extract rightmost blue marker color",
                    "check": "Ensure bbox/mask covers the rightmost blue marker",
                },
            )
            self.assertTrue(result["ready_for_next_step"])
            self.assertIsNotNone(capture_client.last_request)
            user_message = capture_client.last_request.messages[1]
            image_parts = [part for part in user_message.content if isinstance(part, ImageContentPart)]
            self.assertEqual(len(image_parts), 1)
            text_parts = [part for part in user_message.content if isinstance(part, TextContentPart)]
            self.assertTrue(text_parts)
            text_prompt = text_parts[0].text
            self.assertIn("Primary goal: Extract rightmost blue marker color", text_prompt)
            self.assertIn(
                "Verification criteria: Ensure bbox/mask covers the rightmost blue marker",
                text_prompt,
            )


if __name__ == "__main__":
    unittest.main()
