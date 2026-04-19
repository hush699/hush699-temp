"""Tests for the command-line entry point."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from src import main
from src.schemas.core import CodeGeneratorOutput


class MainEntryTest(unittest.TestCase):
    """Verify the CLI entry point wires arguments into the code generator."""

    def test_main_passes_cli_arguments_to_generator(self) -> None:
        """CLI arguments should become the expected `GenerationRequest` fields."""
        fake_output = CodeGeneratorOutput(
            generated_code="print('ok')\n",
            saved_code_path="output/cli_test/chart/direct_chart.py",
            source_image_path="data/customized_1800/3d_21.png",
        )

        with patch("src.main.CodeGenerator") as mock_generator_class, patch(
            "src.main.CodeRunner"
        ) as mock_runner_class:
            mock_generator = mock_generator_class.return_value
            mock_generator.run.return_value = fake_output
            mock_runner = mock_runner_class.return_value
            mock_runner.run.return_value.rendered_image_path = (
                "output/cli_test/chart/direct_chart.png"
            )
            mock_runner.run.return_value.comparison_image_path = (
                "output/cli_test/chart/comparison_chart.png"
            )

            with patch(
                "sys.argv",
                [
                    "python",
                    "--dataset",
                    "customized_1800",
                    "--image",
                    "3d_21.png",
                    "--exp",
                    "cli_test",
                ],
            ):
                exit_code = main.main()

        self.assertEqual(exit_code, 0)
        call_args = mock_generator.run.call_args.args[0]
        self.assertEqual(call_args.dataset_name, "customized_1800")
        self.assertEqual(call_args.source_png_name, "3d_21.png")
        self.assertEqual(call_args.experiment_name, "cli_test")
