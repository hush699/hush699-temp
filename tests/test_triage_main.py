"""Tests for the InitialTriage-only CLI entry point."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import triage_main
from src.schemas.core import InitialTriageResult


class TriageMainEntryTest(unittest.TestCase):
    """Verify triage CLI argument wiring."""

    def test_main_passes_paths_to_initial_triage(self) -> None:
        """CLI args should map to expected source/comparison paths."""
        fake_result = InitialTriageResult(
            route="judge_only",
            reason="Needs direct judging only.",
            issue_summary="Needs direct judging only.",
            evidence_goal="No additional evidence requested; proceed to visual judging.",
            suspected_failure_mode="style_mismatch",
            evidence_goals=[],
        )

        with patch("src.triage_main.InitialTriage") as mock_triage_class, patch(
            "src.triage_main.load_triage_model_name",
            return_value="fake-triage-model",
        ):
            mock_triage = mock_triage_class.return_value
            mock_triage.run.return_value = fake_result

            with patch(
                "sys.argv",
                [
                    "python",
                    "--image",
                    "3d_21.png",
                    "--exp",
                    "real_api_test",
                ],
            ):
                exit_code = triage_main.main()

        self.assertEqual(exit_code, 0)
        generator_output = mock_triage.run.call_args.args[0]
        execution_result = mock_triage.run.call_args.args[1]
        self.assertEqual(generator_output.source_image_path, "")
        self.assertTrue(execution_result.comparison_image_path.endswith("output\\real_api_test\\3d_21\\comparison_3d_21.png"))

    def test_main_supports_cases_dir_batch_mode(self) -> None:
        """When --image is omitted, triage_main should process all cases under --cases-dir."""
        fake_result = InitialTriageResult(
            route="judge_only",
            reason="Needs direct judging only.",
            issue_summary="Needs direct judging only.",
            evidence_goal="No additional evidence requested; proceed to visual judging.",
            suspected_failure_mode="style_mismatch",
            evidence_goals=[],
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            previous_cwd = os.getcwd()
            try:
                os.chdir(temp_dir)
                cases_dir = Path("output") / "batch_triage_test"
                for stem in ("3d_21", "3d_22"):
                    case_dir = cases_dir / stem
                    case_dir.mkdir(parents=True, exist_ok=True)
                    (case_dir / f"comparison_{stem}.png").write_bytes(b"")

                with patch("src.triage_main.InitialTriage") as mock_triage_class, patch(
                    "src.triage_main.load_triage_model_name",
                    return_value="fake-triage-model",
                ):
                    mock_triage = mock_triage_class.return_value
                    mock_triage.run.return_value = fake_result
                    with patch(
                        "sys.argv",
                        [
                            "python",
                            "--exp",
                            "batch_triage_test",
                            "--cases-dir",
                            str(cases_dir),
                        ],
                    ):
                        exit_code = triage_main.main()
                self.assertEqual(exit_code, 0)
                self.assertEqual(mock_triage.run.call_count, 2)
                self.assertTrue((cases_dir / "3d_21" / "triage_3d_21.json").exists())
                self.assertTrue((cases_dir / "3d_22" / "triage_3d_22.json").exists())
            finally:
                os.chdir(previous_cwd)
