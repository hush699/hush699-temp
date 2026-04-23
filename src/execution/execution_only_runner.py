"""Run evidence execution loop directly from a case manifest."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from src.execution.logging_utils import get_logger, log_kv
from src.memory.evidence_memory import EvidenceMemory
from src.modules.evidence_agent import EvidenceFormatter, EvidenceToolExecutionLoop
from src.schemas.core import (
    EvidenceAgentRequest,
    EvidencePlan,
    EvidencePlanStep,
    ImageContext,
    PlanningConstraints,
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


def _validate_rgb_triplet(value: Any, field_name: str) -> list[int]:
    """Validate one RGB triplet from manifest payload."""
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f"{field_name} must be a list with 3 numeric channels")
    normalized: list[int] = []
    for channel in value:
        if not isinstance(channel, (int, float)):
            raise ValueError(f"{field_name} channels must be numeric")
        channel_int = int(round(float(channel)))
        if channel_int < 0 or channel_int > 255:
            raise ValueError(f"{field_name} channels must be in [0, 255]")
        normalized.append(channel_int)
    return normalized


def _parse_known_target_colors_rgb(manifest: dict[str, Any]) -> list[list[int]]:
    """Parse known RGB targets from execution-only manifest."""
    raw = manifest.get("known_target_colors_rgb", [])
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("Manifest field `known_target_colors_rgb` must be a list")
    parsed: list[list[int]] = []
    for index, item in enumerate(raw):
        parsed.append(_validate_rgb_triplet(item, f"known_target_colors_rgb[{index}]"))
    return parsed


def _parse_known_target_color_ranges_rgb(manifest: dict[str, Any]) -> list[dict[str, list[int]]]:
    """Parse known RGB ranges from execution-only manifest."""
    raw = manifest.get("known_target_color_ranges_rgb", [])
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("Manifest field `known_target_color_ranges_rgb` must be a list")
    parsed: list[dict[str, list[int]]] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"known_target_color_ranges_rgb[{index}] must be an object")
        low = _validate_rgb_triplet(item.get("low"), f"known_target_color_ranges_rgb[{index}].low")
        high = _validate_rgb_triplet(item.get("high"), f"known_target_color_ranges_rgb[{index}].high")
        for channel, (low_value, high_value) in enumerate(zip(low, high)):
            if low_value > high_value:
                raise ValueError(
                    f"known_target_color_ranges_rgb[{index}] channel {channel} has low > high"
                )
        parsed.append({"low": low, "high": high})
    return parsed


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
    """Build one-pass mock plan from manifest `plan_steps`."""
    raw_steps = manifest.get("plan_steps", [])
    if not isinstance(raw_steps, list) or not raw_steps:
        raise ValueError("Manifest field `plan_steps` must be a non-empty list")
    step_names: list[str] = []
    for item in raw_steps:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("Every `plan_steps` item must be a non-empty string")
        step_names.append(item.strip())

    target_ref_by_tool = {
        "axis_tool": "axis",
        "segment_from_bbox": "region",
        "verify_tool": "region",
        "color_tool": "region",
        "legend_color_mask_tool": "region",
    }
    steps: list[EvidencePlanStep] = []
    for index, tool_name in enumerate(step_names, start=1):
        spec = tool_registry.get(tool_name)
        if spec is None:
            raise ValueError(f"Unsupported tool in plan_steps: {tool_name}")
        steps.append(
            EvidencePlanStep(
                step_id=f"mock_step_{index}_{tool_name}",
                tool_name=tool_name,
                purpose=spec.description,
                target_ref=target_ref_by_tool.get(tool_name, "global"),
                requires_grounding=spec.requires_grounding,
            )
        )

    return EvidencePlan(
        evidence_goal=f"execution-only:{case_id}",
        planner_note="mock_plan_from_case_manifest",
        resolved_image_mode="unknown",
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
    max_attempts = min(3, max(1, max_attempts))
    strict_stop = _coerce_bool(loop_policy.get("strict_stop", True), default=True)
    known_target_colors_rgb = _parse_known_target_colors_rgb(manifest)
    known_target_color_ranges_rgb = _parse_known_target_color_ranges_rgb(manifest)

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
        known_target_colors_rgb=known_target_colors_rgb,
        known_target_color_ranges_rgb=known_target_color_ranges_rgb,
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
    execution_stats = _build_execution_stats(plan, step_attempts)

    artifact_path = resolved_case_dir / f"execution_only_{case_id}.json"
    payload = {
        "case_id": case_id,
        "case_dir": str(resolved_case_dir),
        "input_png": str(input_png_path),
        "plan": {
            "planner_note": plan.planner_note,
            "resolved_image_mode": plan.resolved_image_mode,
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
        "loop_policy": {
            "max_attempts_per_step": max_attempts,
            "strict_stop": strict_stop,
        },
        "known_target_colors_rgb": known_target_colors_rgb,
        "known_target_color_ranges_rgb": known_target_color_ranges_rgb,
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
            }
            for record in evidence_records
        ],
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
