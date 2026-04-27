"""Tests for the full-pipeline CLI entry point."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src import full_pipeline_main


class FullPipelineMainEntryTest(unittest.TestCase):
    """Verify full-pipeline CLI argument wiring and exit behavior."""

    def _fake_pipeline_result(self, passed: bool) -> SimpleNamespace:
        """Build a minimal fake result object consumed by CLI output logic."""
        return SimpleNamespace(
            generator_output=SimpleNamespace(
                saved_code_path="output/full_cli/chart/direct_chart.py",
            ),
            execution_result=SimpleNamespace(
                rendered_image_path="output/full_cli/chart/direct_chart.png",
                comparison_image_path="output/full_cli/chart/comparison_chart.png",
            ),
            repaired_execution_result=SimpleNamespace(
                rendered_image_path="output/full_cli/chart/direct_repair_chart_round1.png",
                comparison_image_path="output/full_cli/chart/comparison_repair_chart_round1.png",
            ),
            triage_result=SimpleNamespace(route="judge_only"),
            visual_judge_result=SimpleNamespace(verdict="reject"),
            post_repair_result=SimpleNamespace(passed=passed),
        )

    def test_main_passes_cli_arguments_to_pipeline_controller(self) -> None:
        """CLI arguments should map into `GenerationRequest` for full pipeline runs."""
        fake_controller = MagicMock()
        fake_controller.run.return_value = self._fake_pipeline_result(passed=True)

        with patch(
            "src.full_pipeline_main.build_pipeline_controller",
            return_value=fake_controller,
        ):
            with patch(
                "sys.argv",
                [
                    "python",
                    "--dataset",
                    "customized_1800",
                    "--image",
                    "3d_21.png",
                    "--exp",
                    "full_cli",
                    "--chart-spec",
                    "line chart",
                    "--user-goal",
                    "make trend clear",
                ],
            ):
                exit_code = full_pipeline_main.main()

        self.assertEqual(exit_code, 0)
        call_args = fake_controller.run.call_args.args[0]
        self.assertEqual(call_args.dataset_name, "customized_1800")
        self.assertEqual(call_args.source_png_name, "3d_21.png")
        self.assertEqual(call_args.experiment_name, "full_cli")
        self.assertEqual(call_args.chart_spec, "line chart")
        self.assertEqual(call_args.user_goal, "make trend clear")

    def test_main_returns_nonzero_when_post_repair_fails(self) -> None:
        """CLI should return non-zero when post-repair check does not pass."""
        fake_controller = MagicMock()
        fake_controller.run.return_value = self._fake_pipeline_result(passed=False)

        with patch(
            "src.full_pipeline_main.build_pipeline_controller",
            return_value=fake_controller,
        ):
            with patch(
                "sys.argv",
                [
                    "python",
                    "--dataset",
                    "customized_1800",
                    "--image",
                    "3d_21.png",
                    "--exp",
                    "full_cli",
                ],
            ):
                exit_code = full_pipeline_main.main()

        self.assertEqual(exit_code, 1)


if __name__ == "__main__":
    unittest.main()
