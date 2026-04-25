"""Run evidence execution loop directly from a case manifest."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from src.execution.recipe_compiler import compile_recipe_steps, parse_recipe_constraints
from src.execution.logging_utils import get_logger, log_kv
from src.memory.evidence_memory import EvidenceMemory
from src.modules.evidence_agent import EvidenceFormatter, EvidenceToolExecutionLoop
from src.schemas.core import (
    EvidenceAgentRequest,
    EvidencePlan,
    EvidencePlanStep,
    ImageContext,
    PlanningConstraints,
    RecipePlanItem,
    ToolExecutionAttempt,
    TriageEvidenceGoal,
)
from src.tools.segment_from_bbox import SegmentFromBboxTool
from src.tools.tool_registry import ToolRegistry, build_default_tool_registry
from src.tools.tool_runner import ToolRunner
from src.verification.tool_output_verifier import ToolOutputVerifier


def _coerce_bool(value: Any, default: bool) -> bool:
    """Coerce loop policy boolean values from JSON payloads."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off"}:
            return False
    return default


def load_case_manifest(case_dir: Path) -> dict[str, Any]:
    """Load `case_manifest.json` for an execution-only case run."""
    manifest_path = case_dir / "case_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing case manifest: {manifest_path}")
    payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("case_manifest.json must be a JSON object")
    return payload


def build_mock_plan_from_manifest(
    case_id: str,
    manifest: dict[str, Any],
    tool_registry: ToolRegistry,
) -> EvidencePlan:
    """Build one-pass plan from manifest recipe fields or legacy `plan_steps`."""
    plan_payload = manifest.get("plan", {})
    if not isinstance(plan_payload, dict):
        plan_payload = {}

    default_recipe_goal = (
        str(plan_payload.get("goal", manifest.get("goal", ""))).strip() or f"execution-only:{case_id}"
    )
    default_recipe_target_ref = str(plan_payload.get("target_ref", manifest.get("target_ref", ""))).strip()
    recipe_items: list[RecipePlanItem] = []
    raw_recipes = plan_payload.get("recipes", manifest.get("recipes", []))
    if isinstance(raw_recipes, list):
        for item in raw_recipes:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            if not name:
                continue
            recipe_items.append(
                RecipePlanItem(
                    name=name,
                    target_ref=str(item.get("target_ref", "")).strip() or default_recipe_target_ref,
                    goal=str(item.get("goal", "")).strip() or default_recipe_goal,
                )
            )
    if not recipe_items:
        raw_recipe_names = plan_payload.get("recipe_names", manifest.get("recipe_names", []))
        recipe_names: list[str] = []
        if isinstance(raw_recipe_names, list):
            for item in raw_recipe_names:
                if not isinstance(item, str):
                    continue
                normalized = item.strip()
                if normalized:
                    recipe_names.append(normalized)
        fallback_recipe_name = str(plan_payload.get("recipe_name", manifest.get("recipe_name", ""))).strip()
        if not recipe_names and fallback_recipe_name:
            recipe_names = [fallback_recipe_name]
        recipe_items = [
            RecipePlanItem(
                name=name,
                target_ref=default_recipe_target_ref,
                goal=default_recipe_goal,
            )
            for name in recipe_names
        ]

    recipe_constraints = parse_recipe_constraints(
        plan_payload.get(
            "constraints",
            manifest.get("constraints", manifest.get("recipe_constraints", {})),
        )
    )
    if recipe_items:
        recipe_max_steps = recipe_constraints.get("max_steps")
        max_steps = int(recipe_max_steps) if isinstance(recipe_max_steps, int) else None
        compiled_steps: list[EvidencePlanStep] = []
        for recipe_index, recipe in enumerate(recipe_items, start=1):
            compiled_for_recipe = compile_recipe_steps(
                recipe_name=recipe.name,
                tool_registry=tool_registry,
                target_ref=recipe.target_ref,
                max_steps=None,
            )
            for step_index, step in enumerate(compiled_for_recipe, start=1):
                step.step_id = f"recipe_{recipe_index}_step_{step_index}_{step.tool_name}"
                step.recipe_name = recipe.name
                compiled_steps.append(step)
        if max_steps is not None:
            compiled_steps = compiled_steps[: max(1, max_steps)]
        return EvidencePlan(
            evidence_goal=recipe_items[0].goal,
            recipes=recipe_items,
            steps=compiled_steps,
        )

    raw_steps = manifest.get("plan_steps")
    if raw_steps is None:
        raw_steps = plan_payload.get("steps", [])
    if not isinstance(raw_steps, list) or not raw_steps:
        raise ValueError("Manifest field `plan_steps` must be a non-empty list")
    parsed_steps: list[dict[str, Any]] = []
    for index, item in enumerate(raw_steps, start=1):
        if isinstance(item, str):
            tool_name = item.strip()
            if not tool_name:
                raise ValueError("Every string `plan_steps` item must be non-empty")
            parsed_steps.append(
                {
                    "tool_name": tool_name,
                    "step_id": "",
                    "purpose": "",
                    "target_ref": "",
                    "requires_grounding": None,
                }
            )
            continue
        if isinstance(item, dict):
            tool_name = str(item.get("tool_name", "")).strip()
            if not tool_name:
                raise ValueError("Every object `plan_steps` item must include non-empty tool_name")
            parsed_steps.append(
                {
                    "tool_name": tool_name,
                    "step_id": str(item.get("step_id", "")).strip(),
                    "purpose": str(item.get("purpose", "")).strip(),
                    "target_ref": str(item.get("target_ref", "")).strip(),
                    "requires_grounding": item.get("requires_grounding"),
                }
            )
            continue
        raise ValueError(
            f"Unsupported plan_steps[{index}] type: expected string or object, got {type(item)!r}"
        )

    target_ref_by_tool = {
        "axis_tool": "axis",
        "segment_from_bbox": "region",
        "verify_tool": "region",
        "color_tool": "region",
    }
    steps: list[EvidencePlanStep] = []
    for index, item in enumerate(parsed_steps, start=1):
        tool_name = str(item.get("tool_name", "")).strip()
        spec = tool_registry.get(tool_name)
        if spec is None:
            raise ValueError(f"Unsupported tool in plan_steps: {tool_name}")
        raw_requires_grounding = item.get("requires_grounding")
        if isinstance(raw_requires_grounding, bool):
            requires_grounding = raw_requires_grounding
        else:
            requires_grounding = spec.requires_grounding
        step_id = str(item.get("step_id", "")).strip() or f"mock_step_{index}_{tool_name}"
        purpose = str(item.get("purpose", "")).strip() or spec.description
        target_ref = str(item.get("target_ref", "")).strip() or target_ref_by_tool.get(tool_name, "global")
        steps.append(
            EvidencePlanStep(
                step_id=step_id,
                tool_name=tool_name,
                purpose=purpose,
                target_ref=target_ref,
                requires_grounding=requires_grounding,
                recipe_name="legacy_plan_steps",
            )
        )

    return EvidencePlan(
        evidence_goal=f"execution-only:{case_id}",
        recipes=[RecipePlanItem(name="legacy_plan_steps", target_ref="", goal=f"execution-only:{case_id}")],
        steps=steps,
    )


def _build_execution_stats(
    plan: EvidencePlan,
    attempts: list[ToolExecutionAttempt],
) -> dict[str, Any]:
    """Compute execution stats for the execution-only artifact."""
    if not plan.steps:
        return {
            "step_success_rate": 0.0,
            "retry_rate": 0.0,
            "total_steps": 0,
            "total_attempts": len(attempts),
            "common_failure_reasons": [],
        }

    attempts_by_step: dict[str, list[ToolExecutionAttempt]] = {}
    for attempt in attempts:
        attempts_by_step.setdefault(attempt.step_id, []).append(attempt)

    successful_steps = 0
    retried_steps = 0
    failure_reason_counts: dict[str, int] = {}
    for step in plan.steps:
        step_attempts = attempts_by_step.get(step.step_id, [])
        if any(item.accepted for item in step_attempts):
            successful_steps += 1
        if len(step_attempts) > 1:
            retried_steps += 1
        for item in step_attempts:
            if item.accepted:
                continue
            reason = (item.error or item.verifier_note or "unknown_failure").strip()
            failure_reason_counts[reason] = failure_reason_counts.get(reason, 0) + 1

    total_steps = len(plan.steps)
    common_failure_reasons = [
        {"reason": reason, "count": count}
        for reason, count in sorted(
            failure_reason_counts.items(),
            key=lambda pair: pair[1],
            reverse=True,
        )[:3]
    ]
    return {
        "step_success_rate": successful_steps / total_steps,
        "retry_rate": retried_steps / total_steps,
        "total_steps": total_steps,
        "total_attempts": len(attempts),
        "common_failure_reasons": common_failure_reasons,
    }


def _build_recipe_results(
    plan: EvidencePlan,
    attempts: list[ToolExecutionAttempt],
) -> list[dict[str, Any]]:
    """Build per-recipe result-oriented summaries from accepted attempts."""
    if not plan.recipes:
        return []

    accepted_attempts: list[dict[str, Any]] = []
    for attempt in attempts:
        if not attempt.accepted:
            continue
        parsed_payload: Any
        try:
            parsed_payload = json.loads(attempt.payload)
        except json.JSONDecodeError:
            parsed_payload = attempt.payload
        accepted_attempts.append(
            {
                "recipe_name": attempt.recipe_name,
                "step_id": attempt.step_id,
                "tool_name": attempt.tool_name,
                "payload": parsed_payload,
                "verifier_note": attempt.verifier_note,
            }
        )

    return [
        {
            "recipe_name": recipe.name,
            "goal": recipe.goal,
            "target_ref": recipe.target_ref,
            "extracted": [item for item in accepted_attempts if item["recipe_name"] == recipe.name],
        }
        for recipe in plan.recipes
    ]


def run_execution_only_case(case_dir: str) -> Path:
    """Run execution loop directly from one prepared case directory."""
    logger = get_logger(__name__)
    resolved_case_dir = Path(case_dir)
    case_id = resolved_case_dir.name
    manifest = load_case_manifest(resolved_case_dir)

    input_png_name = str(manifest.get("input_png", "ref.png")).strip() or "ref.png"
    input_png_path = resolved_case_dir / input_png_name
    if not input_png_path.exists():
        raise FileNotFoundError(f"Missing input PNG for case: {input_png_path}")

    loop_policy = manifest.get("loop_policy", {})
    if not isinstance(loop_policy, dict):
        loop_policy = {}
    max_attempts = int(loop_policy.get("max_attempts_per_step", 3))
    max_attempts = max(1, max_attempts)
    strict_stop = _coerce_bool(loop_policy.get("strict_stop", True), default=True)

    tool_registry = build_default_tool_registry()
    plan = build_mock_plan_from_manifest(case_id, manifest, tool_registry)
    available_tools = [step.tool_name for step in plan.steps]
    request = EvidenceAgentRequest(
        evidence_goal=plan.evidence_goal,
        triage_route="tool_assisted",
        triage_reason="execution_only_manual_run",
        issue_summary="execution only case run",
        case_dir=str(resolved_case_dir),
        png_stem=case_id,
        triage_artifact_path=str(resolved_case_dir / f"triage_{case_id}.json"),
        triage_evidence_goals=[
            TriageEvidenceGoal(
                target_ref="region",
                evidence_type="Local Region Evidence",
                reason=plan.evidence_goal,
                priority=1,
            )
        ],
        gt_image_path=str(input_png_path),
        generated_image_path=str(input_png_path),
        available_tools=available_tools,
        image_context=ImageContext(
            gt_image_path=str(input_png_path),
            generated_image_path=str(input_png_path),
            comparison_image_path="",
        ),
        planning_constraints=PlanningConstraints(
            max_steps=len(plan.steps),
            max_attempts_per_step=max_attempts,
            allow_segmentation=True,
        ),
    )

    loop = EvidenceToolExecutionLoop(
        tool_runner=ToolRunner(),
        tool_output_verifier=ToolOutputVerifier(),
        segment_tool=SegmentFromBboxTool(),
        tool_registry=tool_registry,
    )
    if not loop.step_model.model_enabled:
        raise RuntimeError(
            "Execution-only runner requires execution model mode. "
            f"Current state is disabled. Reason: {loop.step_model.model_disable_reason or 'unknown'}"
        )
    memory = EvidenceMemory()
    step_attempts = loop.run(
        request,
        plan,
        memory,
        stop_on_step_failure=strict_stop,
    )
    formatter = EvidenceFormatter()
    evidence_records = formatter.run(request.evidence_goal, memory.read_accepted_attempts())
    recipe_results = _build_recipe_results(plan, step_attempts)
    execution_stats = _build_execution_stats(plan, step_attempts)

    artifact_path = resolved_case_dir / f"execution_only_{case_id}.json"
    payload = {
        "case_id": case_id,
        "case_dir": str(resolved_case_dir),
        "input_png": str(input_png_path),
        "plan": {
            "recipes": [
                {
                    "name": recipe.name,
                    "target_ref": recipe.target_ref,
                    "goal": recipe.goal,
                }
                for recipe in plan.recipes
            ],
            "steps": [
                {
                    "step_id": step.step_id,
                    "tool_name": step.tool_name,
                    "purpose": step.purpose,
                    "target_ref": step.target_ref,
                    "requires_grounding": step.requires_grounding,
                    "recipe_name": step.recipe_name,
                }
                for step in plan.steps
            ],
        },
        "loop_policy": {
            "max_attempts_per_step": max_attempts,
            "strict_stop": strict_stop,
        },
        "step_attempts": [
            {
                "step_id": attempt.step_id,
                "tool_name": attempt.tool_name,
                "purpose": attempt.purpose,
                "attempt_index": attempt.attempt_index,
                "accepted": attempt.accepted,
                "verifier_note": attempt.verifier_note,
                "payload": attempt.payload,
                "artifact_paths": attempt.artifact_paths,
                "error": attempt.error,
                "decision_mode": attempt.decision_mode,
                "decision_why": attempt.decision_why,
                "decision_tool_name": attempt.decision_tool_name,
                "decision_tool_args": attempt.decision_tool_args,
                "decision_raw_response": attempt.decision_raw_response,
                "recipe_name": attempt.recipe_name,
            }
            for attempt in step_attempts
        ],
        "evidence_records": [
            {
                "summary": record.summary,
                "source": record.source,
                "artifact_paths": record.artifact_paths,
                "measurement_metadata": record.measurement_metadata,
                "verification_status": record.verification_status,
                "recipe_name": record.recipe_name,
            }
            for record in evidence_records
        ],
        "recipe_results": recipe_results,
        "execution_stats": execution_stats,
    }
    artifact_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    log_kv(
        logger,
        "execution_only_case_completed",
        case_id=case_id,
        artifact_path=str(artifact_path),
        attempt_count=len(step_attempts),
        strict_stop=strict_stop,
    )
    return artifact_path


def run(argv: list[str] | None = None) -> int:
    """Run the execution-only loop for one case."""
    parser = argparse.ArgumentParser(description="Run execution loop only from one case manifest.")
    parser.add_argument(
        "--case-dir",
        required=True,
        help="Case directory containing case_manifest.json and input PNG.",
    )
    args = parser.parse_args(argv)
    artifact_path = run_execution_only_case(args.case_dir)
    print(f"Saved execution-only artifact to: {artifact_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
