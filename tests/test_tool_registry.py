"""Tests for the central evidence tool registry."""

from __future__ import annotations

import unittest

from src.tools.tool_registry import build_default_tool_registry


class ToolRegistryTest(unittest.TestCase):
    """Verify default tool registry contracts."""

    def test_default_registry_contains_expected_tools(self) -> None:
        """Default registry should expose core and upstream-integrated tools."""
        registry = build_default_tool_registry()

        names = registry.list_names()
        self.assertIn("nemotron_bbox_ocr_tool", names)
        self.assertIn("segment_from_bbox", names)
        self.assertIn("axis_tool", names)
        self.assertIn("verify_tool", names)
        self.assertIn("color_tool", names)
        self.assertIn("legend_color_mask_tool", names)

        bbox_spec = registry.get("nemotron_bbox_ocr_tool")
        self.assertIsNotNone(bbox_spec)
        self.assertFalse(bbox_spec.requires_grounding)
        self.assertIn("gt_image_path", bbox_spec.input_contract)

        segment_spec = registry.get("segment_from_bbox")
        self.assertIsNotNone(segment_spec)
        self.assertTrue(segment_spec.requires_grounding)
        self.assertIn("bbox_xyxy_norm", segment_spec.input_contract)

        verify_spec = registry.get("verify_tool")
        self.assertIsNotNone(verify_spec)
        self.assertIn("target_description", verify_spec.input_contract)

        color_spec = registry.get("color_tool")
        self.assertIsNotNone(color_spec)
        self.assertIn("mask_path", color_spec.input_contract)

        legend_spec = registry.get("legend_color_mask_tool")
        self.assertIsNotNone(legend_spec)
        self.assertIn("target_colors_rgb", legend_spec.input_contract)
        self.assertIn("target_color_ranges_rgb", legend_spec.input_contract)

    def test_registry_contracts_match_strict_runtime_args(self) -> None:
        """Contracts should not mark runtime-required args as optional."""
        registry = build_default_tool_registry()

        segment_spec = registry.get("segment_from_bbox")
        self.assertIsNotNone(segment_spec)
        self.assertEqual(segment_spec.input_contract["label"], "string")

        axis_spec = registry.get("axis_tool")
        self.assertIsNotNone(axis_spec)
        self.assertEqual(
            axis_spec.input_contract["axis_context"],
            "dict(optional, text+box summary from bbox_ocr)",
        )

        verify_spec = registry.get("verify_tool")
        self.assertIsNotNone(verify_spec)
        self.assertEqual(verify_spec.input_contract["context"], "dict")

        color_spec = registry.get("color_tool")
        self.assertIsNotNone(color_spec)
        self.assertEqual(color_spec.input_contract["mode"], "string")

        legend_spec = registry.get("legend_color_mask_tool")
        self.assertIsNotNone(legend_spec)
        self.assertEqual(legend_spec.input_contract["label"], "string")
        self.assertEqual(legend_spec.input_contract["keep_axis"], "bool")
        self.assertEqual(legend_spec.output_contract["output_count"], "int")


if __name__ == "__main__":
    unittest.main()
