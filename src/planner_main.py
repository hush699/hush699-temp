"""Command-line entry point for running EvidencePlanner only."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.modules.evidence_agent import EvidencePlanner
from src.schemas.core import (
    EvidencePlannerInput,
    ImageContext,
    PlanningConstraints,
    TriageEvidenceGoal,
)
from src.tools.tool_registry import build_default_tool_registry


def build_parser() -> argparse.ArgumentParser:
    """Build CLI parser for planner-only execution."""
    parser = argparse.ArgumentParser(description="Run ChartCraft EvidencePlanner only.")
    parser.add_argument("--image", required=False, help="Source PNG filename, e.g. 3d_21.png.")
    parser.add_argument("--exp", required=True, help="Experiment name under output/.")
    parser.add_argument(
        "--cases-dir",
        required=False,
        default="",
        help="Optional case root dir. If provided (or --image omitted), run all cases under this directory.",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=3,
        help="Maximum number of planned steps.",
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
        triage_path = case_dir / f"triage_{case_dir.name}.json"
        if triage_path.exists():
            resolved.append(case_dir)
    if not resolved:
        raise FileNotFoundError(f"No case directories with triage artifact found under: {root_dir}")
    return resolved


def _run_one_case(args: argparse.Namespace, planner: EvidencePlanner, case_dir: Path) -> tuple[dict, Path]:
    """Run EvidencePlanner for one case stem and return payload + save path."""
    png_stem = case_dir.name
    triage_path = case_dir / f"triage_{png_stem}.json"
    planner_path = case_dir / f"planner_{png_stem}.json"

    if not triage_path.exists():
        raise FileNotFoundError(f"Triage artifact not found: {triage_path}")

    triage_payload = json.loads(triage_path.read_text(encoding="utf-8"))
    route = str(triage_payload.get("route", "judge_only")).strip() or "judge_only"
    reason = str(triage_payload.get("reason", "")).strip()
    goals_payload = triage_payload.get("evidence_goals", [])
    evidence_goals: list[TriageEvidenceGoal] = []
    if isinstance(goals_payload, list):
        for index, item in enumerate(goals_payload, start=1):
            if not isinstance(item, dict):
                continue
            evidence_goals.append(
                TriageEvidenceGoal(
                    target_ref=str(item.get("target_ref", "global")).strip() or "global",
                    evidence_type=str(item.get("evidence_type", "Series/Object Evidence")).strip()
                    or "Series/Object Evidence",
                    reason=str(item.get("reason", "triage requested additional evidence")).strip()
                    or "triage requested additional evidence",
                    priority=int(item.get("priority", index)),
                )
            )
    evidence_goals.sort(key=lambda goal: goal.priority)

    tool_registry = build_default_tool_registry()
    planner_input = EvidencePlannerInput(
        route=route,
        evidence_goals=evidence_goals,
        available_tools=tool_registry.list_names(),
        tool_registry_specs=[
            {
                "name": spec.name,
                "description": spec.description,
                "requires_grounding": spec.requires_grounding,
                "input_contract": spec.input_contract,
                "output_contract": spec.output_contract,
            }
            for spec in [tool_registry.get(name) for name in tool_registry.list_names()]
            if spec is not None
        ],
        constraints=PlanningConstraints(
            max_steps=max(1, args.max_steps),
            max_attempts_per_step=2,
            allow_segmentation=True,
        ),
        image_context=ImageContext(),
    )
    plan = planner.run(planner_input)

    planner_payload = {
        "route": route,
        "triage_reason": reason,
        "triage_evidence_goals": [
            {
                "target_ref": goal.target_ref,
                "evidence_type": goal.evidence_type,
                "reason": goal.reason,
                "priority": goal.priority,
            }
            for goal in evidence_goals
        ],
        "plan": {
            "evidence_goal": plan.evidence_goal,
            "recipes": [
                {
                    "name": item.name,
                    "target_ref": item.target_ref,
                    "goal": item.goal,
                }
                for item in plan.recipes
            ],
            "steps": [
                {
                    "step_id": step.step_id,
                    "tool_name": step.tool_name,
                    "purpose": step.purpose,
                    "target_ref": step.target_ref,
                    "requires_grounding": step.requires_grounding,
                }
                for step in plan.steps
            ],
        },
    }
    return planner_payload, planner_path


def main() -> int:
    """Run EvidencePlanner using persisted triage artifacts."""
    args = build_parser().parse_args()
    case_dirs = _resolve_case_dirs(args.exp, args.image, args.cases_dir)
    tool_registry = build_default_tool_registry()
    planner = EvidencePlanner(tool_registry=tool_registry)
    failed = 0
    for case_dir in case_dirs:
        stem = case_dir.name
        try:
            planner_payload, planner_path = _run_one_case(args, planner, case_dir)
            planner_path.parent.mkdir(parents=True, exist_ok=True)
            planner_path.write_text(
                json.dumps(planner_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(json.dumps(planner_payload, ensure_ascii=False, indent=2))
            print(f"Saved planner artifact to: {planner_path}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(
                json.dumps(
                    {"image": f"{stem}.png", "planner_error": str(exc)},
                    ensure_ascii=False,
                    indent=2,
                )
            )
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
