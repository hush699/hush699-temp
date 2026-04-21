"""Command-line entry point for running InitialTriage only."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.execution.config import load_triage_model_name
from src.execution.logging_utils import get_logger, log_kv
from src.modules.initial_triage import InitialTriage
from src.schemas.core import CodeExecutionResult, CodeGeneratorOutput


def build_parser() -> argparse.ArgumentParser:
    """Build CLI parser for InitialTriage-only execution."""
    parser = argparse.ArgumentParser(description="Run ChartCraft InitialTriage only.")
    parser.add_argument("--image", required=False, help="Source PNG filename, e.g. 3d_21.png.")
    parser.add_argument("--exp", required=True, help="Experiment name under output/.")
    parser.add_argument(
        "--cases-dir",
        required=False,
        default="",
        help="Optional case root dir. If provided (or --image omitted), run all cases under this directory.",
    )
    return parser


def _resolve_case_dirs(exp: str, image: str | None, cases_dir: str) -> list[Path]:
    """Resolve case directories from one image or by scanning a case root."""
    root_dir = Path(cases_dir) if cases_dir else (Path("output") / exp)
    if image:
        return [root_dir / Path(image).stem]

    if not root_dir.exists():
        raise FileNotFoundError(f"Cases directory not found: {root_dir}")
    resolved: list[Path] = []
    for case_dir in sorted(path for path in root_dir.iterdir() if path.is_dir()):
        comparison_path = case_dir / f"comparison_{case_dir.name}.png"
        if comparison_path.exists():
            resolved.append(case_dir)
    if not resolved:
        raise FileNotFoundError(f"No case directories with comparison PNG found under: {root_dir}")
    return resolved


def _run_one_case(triage: InitialTriage, case_dir: Path) -> dict:
    """Run triage for one case stem and return payload."""
    png_stem = case_dir.name
    saved_code_path = case_dir / f"direct_{png_stem}.py"
    rendered_image_path = case_dir / f"direct_{png_stem}.png"
    comparison_image_path = case_dir / f"comparison_{png_stem}.png"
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

    return {
        "image": f"{png_stem}.png",
        "route": result.route,
        "suspected_failure_type": result.suspected_failure_mode,
        "image_mode": result.image_mode,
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


def main() -> int:
    """Run InitialTriage using existing generated artifacts."""
    args = build_parser().parse_args()
    logger = get_logger(__name__)
    triage = InitialTriage(model_name=load_triage_model_name())
    case_dirs = _resolve_case_dirs(args.exp, args.image, args.cases_dir)
    failed = 0
    for case_dir in case_dirs:
        stem = case_dir.name
        try:
            payload = _run_one_case(triage, case_dir)
            triage_path = case_dir / f"triage_{stem}.json"
            triage_path.parent.mkdir(parents=True, exist_ok=True)
            triage_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            print(f"Saved triage artifact to: {triage_path}")
            log_kv(logger, "triage_case_completed", image=f"{stem}.png", triage_path=str(triage_path))
        except Exception as exc:  # noqa: BLE001
            failed += 1
            log_kv(logger, "triage_case_failed", image=f"{stem}.png", error=str(exc))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
