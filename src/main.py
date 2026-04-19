"""Command-line entry point for running the code generator."""

from __future__ import annotations

import argparse

from src.execution.code_runner import CodeRunner
from src.modules.code_generator import CodeGenerator
from src.schemas.core import GenerationRequest


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for code generation runs."""
    parser = argparse.ArgumentParser(description="Run ChartCraft code generation.")
    parser.add_argument(
        "--dataset",
        required=True,
        help="Folder name under data/ that contains the source PNG.",
    )
    parser.add_argument(
        "--image",
        required=True,
        help="PNG filename to read from the selected dataset folder.",
    )
    parser.add_argument(
        "--exp",
        required=True,
        help="Experiment name used for the output subdirectory.",
    )
    parser.add_argument(
        "--chart-spec",
        default="",
        help="Optional chart specification string.",
    )
    parser.add_argument(
        "--user-goal",
        default="",
        help="Optional user goal string.",
    )
    return parser


def main() -> int:
    """Run the code generator from command-line arguments."""
    args = build_parser().parse_args()
    generator = CodeGenerator()
    code_runner = CodeRunner()
    result = generator.run(
        GenerationRequest(
            chart_spec=args.chart_spec,
            user_goal=args.user_goal,
            dataset_name=args.dataset,
            source_png_name=args.image,
            experiment_name=args.exp,
        )
    )
    execution_result = code_runner.run(result)
    print(result.generated_code)
    print(f"Saved code to: {result.saved_code_path}")
    print(f"Rendered image to: {execution_result.rendered_image_path}")
    print(f"Comparison image to: {execution_result.comparison_image_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
