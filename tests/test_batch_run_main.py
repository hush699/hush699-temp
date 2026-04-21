"""Tests for the batch generation CLI entry point."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import batch_run_main
from src.schemas.core import CodeGeneratorOutput


class BatchMainEntryTest(unittest.TestCase):
    """Verify batch CLI argument wiring and summary persistence."""

    def test_batch_main_runs_explicit_images_and_writes_summary(self) -> None:
        """Explicit `--images` should run each image and save a summary JSON."""
        fake_output = CodeGeneratorOutput(
            generated_code="print('ok')\n",
            saved_code_path="output/batch_exp/3d_21/direct_3d_21.py",
            source_image_path="data/customized_1800/3d_21.png",
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            previous_cwd = os.getcwd()
            try:
                os.chdir(temp_dir)
                with patch("src.batch_run_main.CodeGenerator") as mock_generator_class, patch(
                    "src.batch_run_main.CodeRunner"
                ) as mock_runner_class:
                    mock_generator = mock_generator_class.return_value
                    mock_generator.run.return_value = fake_output
                    mock_runner = mock_runner_class.return_value
                    mock_runner.run.return_value.rendered_image_path = "output/batch_exp/3d_21/direct_3d_21.png"
                    mock_runner.run.return_value.comparison_image_path = (
                        "output/batch_exp/3d_21/comparison_3d_21.png"
                    )

                    with patch(
                        "sys.argv",
                        [
                            "python",
                            "--dataset",
                            "customized_1800",
                            "--exp",
                            "batch_exp",
                            "--images",
                            "3d_21.png",
                            "3d_22.png",
                        ],
                    ):
                        exit_code = batch_run_main.main()

                self.assertEqual(exit_code, 0)
                self.assertEqual(mock_generator.run.call_count, 2)
                summary_path = Path("output") / "batch_exp" / "batch_summary.json"
                self.assertTrue(summary_path.exists())
                summary_payload = json.loads(summary_path.read_text(encoding="utf-8"))
                self.assertEqual(summary_payload["requested_count"], 2)
                self.assertEqual(summary_payload["executed_count"], 2)
                self.assertEqual(summary_payload["failed_count"], 0)
            finally:
                os.chdir(previous_cwd)

    def test_batch_main_returns_nonzero_when_any_item_fails(self) -> None:
        """Any item failure should produce non-zero exit code and failure summary."""
        with tempfile.TemporaryDirectory() as temp_dir:
            previous_cwd = os.getcwd()
            try:
                os.chdir(temp_dir)
                with patch("src.batch_run_main.CodeGenerator") as mock_generator_class, patch(
                    "src.batch_run_main.CodeRunner"
                ) as mock_runner_class:
                    mock_generator = mock_generator_class.return_value
                    mock_runner = mock_runner_class.return_value
                    mock_generator.run.side_effect = [RuntimeError("boom"), RuntimeError("boom2")]
                    mock_runner.run.return_value.rendered_image_path = ""
                    mock_runner.run.return_value.comparison_image_path = ""

                    with patch(
                        "sys.argv",
                        [
                            "python",
                            "--dataset",
                            "customized_1800",
                            "--exp",
                            "batch_exp_fail",
                            "--images",
                            "3d_21.png",
                            "3d_22.png",
                        ],
                    ):
                        exit_code = batch_run_main.main()

                self.assertEqual(exit_code, 1)
                summary_path = Path("output") / "batch_exp_fail" / "batch_summary.json"
                summary_payload = json.loads(summary_path.read_text(encoding="utf-8"))
                self.assertEqual(summary_payload["failed_count"], 2)
                self.assertEqual(summary_payload["success_count"], 0)
            finally:
                os.chdir(previous_cwd)


if __name__ == "__main__":
    unittest.main()
