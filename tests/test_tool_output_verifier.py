"""Tests for tool output verification contracts."""

from __future__ import annotations

import json
import unittest

from src.schemas.core import ToolOutput
from src.verification.tool_output_verifier import ToolOutputVerifier


class ToolOutputVerifierTest(unittest.TestCase):
    """Validate per-tool payload checks before evidence acceptance."""

    def test_verifier_accepts_bbox_ocr_payload(self) -> None:
        """Nemotron bbox+ocr payload should pass when required keys exist."""
        verifier = ToolOutputVerifier()
        payload = json.dumps(
            {
                "tool_history_path": "a.json",
                "ocr_tool_history_path": "a.json",
                "num_ocr_items": 3,
            },
            ensure_ascii=False,
        )
        verified = verifier.run([ToolOutput(tool_name="nemotron_bbox_ocr_tool", payload=payload)])
        self.assertEqual(len(verified), 1)
        self.assertEqual(verified[0].verifier_note, "verified_bbox_ocr_payload")

    def test_verifier_rejects_invalid_segment_payload(self) -> None:
        """Segment payload should be rejected when bbox field is malformed."""
        verifier = ToolOutputVerifier()
        payload = json.dumps(
            {
                "summary_json_path": "a.json",
                "mask_path": "a.png",
                "overlay_path": "b.png",
                "mask_area_pixels": 20,
                "grounding_bbox_xyxy_norm": [0.2, 0.3],
            },
            ensure_ascii=False,
        )
        verified = verifier.run([ToolOutput(tool_name="segment_from_bbox", payload=payload)])
        self.assertEqual(verified, [])

    def test_verifier_accepts_axis_verify_color_payloads(self) -> None:
        """Axis, verify, and color tool payloads should pass minimal contract checks."""
        verifier = ToolOutputVerifier()
        axis_payload = json.dumps({"visible_ticks": [20, 30, 40], "tick_step": 10.0}, ensure_ascii=False)
        verify_payload = json.dumps(
            {
                "ready_for_next_step": True,
                "needs_refinement": False,
                "confidence": 0.9,
                "reason": "usable",
                "refined_box_xyxy_norm": [0.1, 0.2, 0.3, 0.4],
            },
            ensure_ascii=False,
        )
        color_payload = json.dumps({"sample_pixel_count": 100, "dominant_color_rgb": [96, 128, 32]}, ensure_ascii=False)
        verified = verifier.run(
            [
                ToolOutput(tool_name="axis_tool", payload=axis_payload),
                ToolOutput(tool_name="verify_tool", payload=verify_payload),
                ToolOutput(tool_name="color_tool", payload=color_payload),
            ]
        )
        self.assertEqual(len(verified), 3)

    def test_verifier_accepts_legend_keep_each_payload(self) -> None:
        """Legend keep-each payload should pass when required compatibility keys exist."""
        verifier = ToolOutputVerifier()
        payload = json.dumps(
            {
                "summary_json_path": "legend_keep_each_summary.json",
                "output_count": 2,
                "outputs": [
                    {
                        "mask_path": "legend_keep_01_mask.png",
                        "masked_image_path": "legend_keep_01.png",
                        "summary_json_path": "legend_keep_01.json",
                        "replaced_pixel_count": 31,
                    },
                    {
                        "mask_path": "legend_keep_02_mask.png",
                        "masked_image_path": "legend_keep_02.png",
                        "summary_json_path": "legend_keep_02.json",
                        "replaced_pixel_count": 22,
                    },
                ],
                "mask_path": "legend_keep_01_mask.png",
                "masked_image_path": "legend_keep_01.png",
                "replaced_pixel_count": 31,
            },
            ensure_ascii=False,
        )
        verified = verifier.run(
            [ToolOutput(tool_name="legend_color_mask_tool", payload=payload)]
        )
        self.assertEqual(len(verified), 1)
        self.assertEqual(verified[0].verifier_note, "verified_legend_color_mask_payload")

    def test_verifier_rejects_legend_payload_without_outputs(self) -> None:
        """Legend payload should fail when output_count and outputs mismatch."""
        verifier = ToolOutputVerifier()
        payload = json.dumps(
            {
                "summary_json_path": "legend_keep_each_summary.json",
                "output_count": 2,
                "outputs": [
                    {
                        "mask_path": "legend_keep_01_mask.png",
                        "masked_image_path": "legend_keep_01.png",
                        "summary_json_path": "legend_keep_01.json",
                        "replaced_pixel_count": 31,
                    }
                ],
                "mask_path": "legend_keep_01_mask.png",
                "masked_image_path": "legend_keep_01.png",
                "replaced_pixel_count": 31,
            },
            ensure_ascii=False,
        )
        verified = verifier.run(
            [ToolOutput(tool_name="legend_color_mask_tool", payload=payload)]
        )
        self.assertEqual(verified, [])


if __name__ == "__main__":
    unittest.main()
