"""Tests for ToolRunner artifact persistence."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from src.schemas.core import ToolRunRequest
from src.tools.nemotron_bbox_tool import NemotronBBoxResult, NemotronDetection
from src.tools.ocr_from_bboxes_tool import OcrFromBboxesResult
from src.tools.tool_runner import ToolRunner


class _FakeBBoxTool:
    """Fake bbox tool that returns deterministic detections."""

    def run(self, image_path: str) -> NemotronBBoxResult:
        """Return one fake detection for predictable tests."""
        return NemotronBBoxResult(
            input_image_path=image_path,
            detector="fake-detector",
            device="cpu",
            detections=[
                NemotronDetection(
                    label="legend",
                    score=0.91,
                    box=[0.1, 0.2, 0.3, 0.4],
                )
            ],
        )


class _FakeOcrTool:
    """Fake OCR tool that writes a deterministic enriched JSON."""

    def run(
        self,
        image_path: str,
        detections_json_path: str,
        output_json_path: str,
        save_crops_dir: str,
    ) -> OcrFromBboxesResult:
        """Write a small OCR output payload and return its metadata."""
        assert Path(detections_json_path).exists()
        output_path = Path(output_json_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(
                {
                    "image": image_path,
                    "detections_json": detections_json_path,
                    "num_detections": 1,
                    "items": [{"id": 0, "label": "legend", "ocr": {"text": "Series A"}}],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        crops_dir = Path(save_crops_dir)
        crops_dir.mkdir(parents=True, exist_ok=True)
        return OcrFromBboxesResult(
            output_json_path=str(output_path),
            crops_dir=str(crops_dir),
            num_items=1,
        )


class ToolRunnerTest(unittest.TestCase):
    """Verify tool-history artifact behavior."""

    def test_run_persists_tool_history_json(self) -> None:
        """Tool runner should save bbox JSON under case/tool_history."""
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "real_api_test" / "3d_21"
            case_dir.mkdir(parents=True, exist_ok=True)
            gt_path = case_dir / "gt_3d_21.png"
            Image.new("RGB", (200, 120), color=(255, 255, 255)).save(gt_path)
            runner = ToolRunner(bbox_tool=_FakeBBoxTool(), ocr_tool=_FakeOcrTool())

            outputs = runner.run(
                ToolRunRequest(
                    evidence_goal="locate chart elements on gt figure",
                    case_dir=str(case_dir),
                    png_stem="3d_21",
                    gt_image_path=str(gt_path),
                    generated_image_path=str(case_dir / "direct_3d_21.png"),
                )
            )

            self.assertEqual(len(outputs), 1)
            payload = json.loads(outputs[0].payload)
            saved_path = Path(payload["tool_history_path"])
            labeled_path = Path(payload["labeled_image_path"])
            ocr_path = Path(payload["ocr_tool_history_path"])
            ocr_crops_dir = Path(payload["ocr_crops_dir"])
            self.assertTrue(labeled_path.exists())
            self.assertTrue(saved_path.exists())
            self.assertTrue(ocr_path.exists())
            self.assertTrue(ocr_crops_dir.exists())
            self.assertIn("tool_history", str(saved_path))
            self.assertEqual(payload["num_detections"], 1)
            self.assertEqual(payload["num_ocr_items"], 1)
            self.assertEqual(outputs[0].tool_name, "nemotron_bbox_ocr_tool")
            self.assertEqual(saved_path, ocr_path)

            tmp_bbox_json = case_dir / "tool_history" / "_tmp_tool_bbox_3d_21.json"
            self.assertFalse(tmp_bbox_json.exists())
            ocr_doc = json.loads(ocr_path.read_text(encoding="utf-8"))
            self.assertEqual(ocr_doc["items"][0]["ocr"]["text"], "Series A")

    def test_run_tolerates_tmp_cleanup_failure(self) -> None:
        """Tool runner should not fail the run when tmp JSON cleanup cannot unlink."""
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "cleanup_fail" / "case_1"
            case_dir.mkdir(parents=True, exist_ok=True)
            gt_path = case_dir / "gt_case_1.png"
            Image.new("RGB", (120, 80), color=(255, 255, 255)).save(gt_path)
            runner = ToolRunner(bbox_tool=_FakeBBoxTool(), ocr_tool=_FakeOcrTool())

            with patch("pathlib.Path.unlink", side_effect=PermissionError("file locked")):
                outputs = runner.run(
                    ToolRunRequest(
                        evidence_goal="collect bbox and ocr",
                        case_dir=str(case_dir),
                        png_stem="case_1",
                        gt_image_path=str(gt_path),
                        generated_image_path=str(case_dir / "direct_case_1.png"),
                    )
                )

            self.assertEqual(len(outputs), 1)
            payload = json.loads(outputs[0].payload)
            self.assertTrue(Path(payload["ocr_tool_history_path"]).exists())


if __name__ == "__main__":
    unittest.main()
