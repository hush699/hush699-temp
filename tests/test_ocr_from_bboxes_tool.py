"""Tests for OCR-from-bboxes tool wrapper."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.tools.ocr_from_bboxes_tool import OcrFromBboxesTool


class OcrFromBboxesToolTest(unittest.TestCase):
    """Verify OCR wrapper invocation and output parsing."""

    def test_run_parses_output_json(self) -> None:
        """Wrapper should return item count from generated OCR JSON."""
        with tempfile.TemporaryDirectory() as temp_dir:
            tool = OcrFromBboxesTool(script_path=Path(temp_dir) / "run_ocr.py")
            tool.script_path.write_text("# fake", encoding="utf-8")

            output_json = Path(temp_dir) / "tool_ocr.json"
            output_json.write_text(
                json.dumps({"num_detections": 3, "items": [{}, {}, {}]}),
                encoding="utf-8",
            )

            with patch("subprocess.run") as mock_run:
                mock_run.return_value.returncode = 0
                result = tool.run(
                    image_path="image.png",
                    detections_json_path="tool_bbox.json",
                    output_json_path=str(output_json),
                    save_crops_dir=str(Path(temp_dir) / "ocr_crops"),
                )

            self.assertEqual(result.num_items, 3)
            self.assertTrue(Path(result.crops_dir).exists())

    def test_run_raises_when_script_missing(self) -> None:
        """Wrapper should fail fast for missing OCR script path."""
        tool = OcrFromBboxesTool(script_path="missing_run_ocr.py")
        with self.assertRaises(FileNotFoundError):
            tool.run(
                image_path="image.png",
                detections_json_path="tool_bbox.json",
                output_json_path="tool_ocr.json",
                save_crops_dir="ocr_crops",
            )

    def test_default_script_path_is_repo_local(self) -> None:
        """Default OCR script should resolve inside current repo tools directory."""
        tool = OcrFromBboxesTool()
        expected_tail = Path("src/tools/ocr_text/run_ocr.py").as_posix()
        self.assertTrue(tool.script_path.as_posix().endswith(expected_tail))


if __name__ == "__main__":
    unittest.main()
