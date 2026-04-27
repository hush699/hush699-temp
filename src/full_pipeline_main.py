"""Command-line entry point for running the full chart-repair pipeline."""

from __future__ import annotations

import argparse

from src.execution.code_runner import CodeRunner
from src.execution.triage_artifact_io import resolve_triage_output_path
from src.memory.evidence_memory import EvidenceMemory
from src.memory.repair_memory import RepairMemory
from src.modules.code_generator import CodeGenerator
from src.modules.code_repair import CodeRepair
from src.modules.evidence_agent import EvidenceAgent
from src.modules.initial_triage import InitialTriage
from src.modules.post_repair_judge import PostRepairJudge
from src.modules.visual_judge import VisualJudge
from src.pipeline.controller import PipelineController
from src.schemas.core import GenerationRequest
from src.tools.tool_runner import ToolRunner
from src.verification.tool_output_verifier import ToolOutputVerifier


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for full pipeline runs."""
    parser = argparse.ArgumentParser(description="Run full ChartCraft repair pipeline.")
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


def build_pipeline_controller() -> PipelineController:
    """Build the default full-pipeline controller with concrete modules."""
    return PipelineController(
        code_generator=CodeGenerator(),
        code_runner=CodeRunner(),
        initial_triage=InitialTriage(),
        tool_runner=ToolRunner(),
        tool_output_verifier=ToolOutputVerifier(),
        evidence_agent=EvidenceAgent(),
        visual_judge=VisualJudge(),
        code_repair=CodeRepair(),
        post_repair_judge=PostRepairJudge(),
        evidence_memory=EvidenceMemory(),
        repair_memory=RepairMemory(),
    )


def main() -> int:
    """Execute a full pipeline run from CLI arguments."""
    args = build_parser().parse_args()
    controller = build_pipeline_controller()
    result = controller.run(
        GenerationRequest(
            chart_spec=args.chart_spec,
            user_goal=args.user_goal,
            dataset_name=args.dataset,
            source_png_name=args.image,
            experiment_name=args.exp,
        )
    )
    triage_path = resolve_triage_output_path(result.generator_output.saved_code_path)
    print(f"Saved code to: {result.generator_output.saved_code_path}")
    print(f"Rendered image to: {result.execution_result.rendered_image_path}")
    print(f"Comparison image to: {result.execution_result.comparison_image_path}")
    if result.repaired_execution_result is not None:
        print(
            "Repaired rendered image to: "
            f"{result.repaired_execution_result.rendered_image_path}"
        )
        print(
            "Repaired comparison image to: "
            f"{result.repaired_execution_result.comparison_image_path}"
        )
    print(f"Triage artifact to: {triage_path}")
    print(f"Triage route: {result.triage_result.route}")
    print(f"Visual judge verdict: {result.visual_judge_result.verdict}")
    print(f"Post-repair passed: {result.post_repair_result.passed}")
    return 0 if result.post_repair_result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
