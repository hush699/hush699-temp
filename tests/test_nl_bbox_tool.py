"""Tests for natural-language bbox tool parsing and artifacts."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from src.schemas.model import ModelRequest, ModelResponse
from src.tools.nl_bbox_tool import NLBBoxTool


class _FakeModelClient:
    """Small fake client that returns preconfigured response content."""

    def __init__(self, response_content: str) -> None:
        """Store deterministic response payload."""
        self.response_content = response_content

    def generate(self, model_request: ModelRequest) -> ModelResponse:
        """Return deterministic model response."""
        return ModelResponse(
            model_name=model_request.model_name,
            content=self.response_content,
            raw_response=self.response_content,
        )


class NLBBoxToolTest(unittest.TestCase):
    """Validate nl-bbox response parsing and output persistence."""

    def test_run_parses_valid_json_and_writes_artifacts(self) -> None:
        """Tool should parse bbox JSON, save overlay, and save summary."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            image_path = temp_path / "chart.png"
            output_dir = temp_path / "tool_history"
            Image.new("RGB", (100, 80), color=(255, 255, 255)).save(image_path)

            client = _FakeModelClient(
                json.dumps(
                    {
                        "bbox_xyxy_norm": [0.1, 0.2, 0.7, 0.8],
                        "confidence": 0.87,
                        "reason": "best matching area",
                    },
                    ensure_ascii=False,
                )
            )
            tool = NLBBoxTool(model_client=client)
            result = tool.run(
                image_path=str(image_path),
                query="locate legend area",
                output_dir=str(output_dir),
                label="legend",
            )

            self.assertEqual(result.bbox_xyxy_norm, [0.1, 0.2, 0.7, 0.8])
            self.assertEqual(result.bbox_xyxy_pixel, [10, 16, 70, 64])
            self.assertAlmostEqual(result.confidence or 0.0, 0.87)
            self.assertEqual(result.reason, "best matching area")
            self.assertTrue(Path(result.overlay_path).exists())
            self.assertTrue(Path(result.summary_json_path).exists())
            summary = json.loads(Path(result.summary_json_path).read_text(encoding="utf-8"))
            self.assertEqual(summary["query"], "locate legend area")

    def test_run_parses_code_fence_json(self) -> None:
        """Tool should extract bbox JSON wrapped in markdown code fences."""
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "chart.png"
            Image.new("RGB", (60, 40), color=(255, 255, 255)).save(image_path)
            tool = NLBBoxTool(
                model_client=_FakeModelClient(
                    "```json\n"
                    '{"bbox_xyxy_norm":[0.2,0.25,0.8,0.9],"reason":"from fence"}\n'
                    "```"
                )
            )
            result = tool.run(
                image_path=str(image_path),
                query="find highlighted bar",
                output_dir=temp_dir,
            )
            self.assertEqual(result.bbox_xyxy_norm, [0.2, 0.25, 0.8, 0.9])
            self.assertEqual(result.reason, "from fence")

    def test_run_rejects_invalid_json_response(self) -> None:
        """Tool should fail when model response is not JSON."""
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "chart.png"
            Image.new("RGB", (60, 40), color=(255, 255, 255)).save(image_path)
            tool = NLBBoxTool(model_client=_FakeModelClient("not a json object"))
            with self.assertRaises(ValueError):
                tool.run(
                    image_path=str(image_path),
                    query="locate object",
                    output_dir=temp_dir,
                )

    def test_run_rejects_invalid_bbox_after_clamp(self) -> None:
        """Tool should fail when bbox ordering is invalid after normalization."""
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "chart.png"
            Image.new("RGB", (60, 40), color=(255, 255, 255)).save(image_path)
            tool = NLBBoxTool(
                model_client=_FakeModelClient('{"bbox_xyxy_norm":[0.9,0.2,0.1,0.8]}')
            )
            with self.assertRaises(ValueError):
                tool.run(
                    image_path=str(image_path),
                    query="locate object",
                    output_dir=temp_dir,
                )


if __name__ == "__main__":
    unittest.main()

