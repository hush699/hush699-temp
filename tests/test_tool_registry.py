"""Tests for the central evidence tool registry."""

from __future__ import annotations

import unittest

from src.tools.tool_registry import build_default_tool_registry


class ToolRegistryTest(unittest.TestCase):
    """Verify default tool registry contracts."""

    def test_default_registry_contains_two_tools(self) -> None:
        """Default registry should expose bbox+ocr and segmentation tools."""
        registry = build_default_tool_registry()

        names = registry.list_names()
        self.assertIn("nemotron_bbox_ocr_tool", names)
        self.assertIn("segment_from_bbox", names)

        bbox_spec = registry.get("nemotron_bbox_ocr_tool")
        self.assertIsNotNone(bbox_spec)
        self.assertFalse(bbox_spec.requires_grounding)
        self.assertIn("gt_image_path", bbox_spec.input_contract)

        segment_spec = registry.get("segment_from_bbox")
        self.assertIsNotNone(segment_spec)
        self.assertTrue(segment_spec.requires_grounding)
        self.assertIn("bbox_xyxy_norm", segment_spec.input_contract)


if __name__ == "__main__":
    unittest.main()
