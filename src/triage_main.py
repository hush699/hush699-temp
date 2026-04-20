"""Command-line entry point for running InitialTriage only."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.execution.config import load_triage_model_name
from src.modules.initial_triage import InitialTriage
from src.schemas.core import CodeExecutionResult, CodeGeneratorOutput


def build_parser() -> argparse.ArgumentParser:
    """Build CLI parser for InitialTriage-only execution."""
    parser = argparse.ArgumentParser(description="Run ChartCraft InitialTriage only.")
    parser.add_argument("--image", required=True, help="Source PNG filename, e.g. 3d_21.png.")
    parser.add_argument("--exp", required=True, help="Experiment name under output/.")
    return parser


def main() -> int:
    """Run InitialTriage using existing generated artifacts."""
    args = build_parser().parse_args()
    png_stem = Path(args.image).stem

    output_dir = Path("output") / args.exp / png_stem
    saved_code_path = output_dir / f"direct_{png_stem}.py"
    rendered_image_path = output_dir / f"direct_{png_stem}.png"
    comparison_image_path = output_dir / f"comparison_{png_stem}.png"
    triage_output_path = output_dir / f"triage_{png_stem}.json"

    triage = InitialTriage(model_name=load_triage_model_name())
    result = triage.run(
        CodeGeneratorOutput(
            generated_code="",
            saved_code_path=str(saved_code_path),
            source_image_path="",
        ),
        CodeExecutionResult(
            success=True,
            rendered_image_path=str(rendered_image_path),
            comparison_image_path=str(comparison_image_path),
            stdout="",
            stderr="",
            return_code=0,
        ),
    )

    payload = {
        "route": result.route,
        "suspected_failure_type": result.suspected_failure_mode,
        "reason": result.reason,
        "evidence_goals": [
            {
                "target_ref": goal.target_ref,
                "evidence_type": goal.evidence_type,
                "reason": goal.reason,
                "priority": goal.priority,
            }
            for goal in result.evidence_goals
        ],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    triage_output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    print(f"Saved triage to: {triage_output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
