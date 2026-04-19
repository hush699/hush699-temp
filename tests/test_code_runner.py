"""Tests for executing generated code and collecting rendered output."""

from __future__ import annotations

import os
import tempfile
import unittest

import matplotlib.pyplot as plt

from src.execution.code_runner import CodeRunner
from src.schemas.core import CodeGeneratorOutput


class CodeRunnerTest(unittest.TestCase):
    """Verify generated code execution and rendered artifact capture."""

    def test_run_captures_generated_png(self) -> None:
        """CodeRunner should preserve a PNG created by the executed script."""
        with tempfile.TemporaryDirectory() as temp_dir:
            exp_dir = os.path.join(temp_dir, "exp_one", "chart_001")
            os.makedirs(exp_dir, exist_ok=True)
            code_path = os.path.join(exp_dir, "direct_chart_001.py")
            script = (
                "import matplotlib.pyplot as plt\n"
                "plt.plot([0, 1], [0, 1])\n"
                "plt.savefig('manual_chart.png', bbox_inches='tight')\n"
            )
            with open(code_path, "w", encoding="utf-8") as handle:
                handle.write(script)

            figure, axis = plt.subplots(figsize=(1, 1))
            axis.plot([0, 1], [1, 0])
            axis.axis("off")
            figure.savefig(os.path.join(exp_dir, "gt_chart.png"), bbox_inches="tight")
            plt.close(figure)

            runner = CodeRunner()
            result = runner.run(
                CodeGeneratorOutput(
                    generated_code=script,
                    saved_code_path=code_path,
                    source_image_path=os.path.join(exp_dir, "gt_chart.png"),
                )
            )

            self.assertTrue(result.success)
            self.assertTrue(os.path.exists(result.rendered_image_path))
            self.assertTrue(os.path.exists(result.comparison_image_path))
            self.assertEqual(result.return_code, 0)
