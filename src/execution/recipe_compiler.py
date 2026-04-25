"""Compile constrained planner recipes into executable evidence-plan steps."""

from __future__ import annotations

from typing import Any

from src.execution.logging_utils import get_logger, log_kv
from src.schemas.core import EvidencePlanStep
from src.tools.tool_registry import ToolRegistry


_RECIPE_TOOL_ORDER: dict[str, list[str]] = {
    "axis_range_recipe": [
        "nemotron_bbox_ocr_tool",
        "axis_tool",
        "axis_confirm_tool",
    ],
    "color_mismatch_recipe": [
        "nemotron_bbox_ocr_tool",
        "segment_from_bbox",
        "verify_tool",
        "color_tool",
    ],
}


def list_supported_recipes() -> list[str]:
    """Return all supported constrained recipe names."""
    return list(_RECIPE_TOOL_ORDER.keys())


def compile_recipe_steps(
    recipe_name: str,
    tool_registry: ToolRegistry,
    *,
    available_tools: list[str] | None = None,
    target_ref: str = "",
    max_steps: int | None = None,
) -> list[EvidencePlanStep]:
    """Compile one recipe name into ordered `EvidencePlanStep[]`."""
    logger = get_logger(__name__)
    normalized_recipe = (recipe_name or "").strip()
    if normalized_recipe not in _RECIPE_TOOL_ORDER:
        raise ValueError(f"Unsupported recipe_name: {normalized_recipe}")

    available = set(available_tools or tool_registry.list_names())
    ordered_tools = _RECIPE_TOOL_ORDER[normalized_recipe]
    default_target_ref = "axis" if normalized_recipe == "axis_range_recipe" else "region"
    resolved_target_ref = (target_ref or "").strip() or default_target_ref

    steps: list[EvidencePlanStep] = []
    for index, tool_name in enumerate(ordered_tools, start=1):
        spec = tool_registry.get(tool_name)
        if spec is None:
            continue
        if tool_name not in available:
            continue
        steps.append(
            EvidencePlanStep(
                step_id=f"recipe_step_{index}_{tool_name}",
                tool_name=tool_name,
                purpose=spec.description,
                target_ref=resolved_target_ref if tool_name != "nemotron_bbox_ocr_tool" else "global",
                requires_grounding=spec.requires_grounding,
                recipe_name=normalized_recipe,
            )
        )

    if max_steps is not None:
        steps = steps[: max(1, int(max_steps))]
    log_kv(
        logger,
        "recipe_compiled",
        recipe_name=normalized_recipe,
        step_count=len(steps),
        target_ref=resolved_target_ref,
    )
    return steps


def infer_recipe_name(goal_text: str) -> str:
    """Infer fallback recipe from a free-text evidence goal."""
    lowered = (goal_text or "").lower()
    if any(token in lowered for token in ["axis", "tick", "scale", "ylim", "x-axis", "y-axis"]):
        return "axis_range_recipe"
    return "color_mismatch_recipe"


def parse_recipe_constraints(payload: Any) -> dict[str, Any]:
    """Parse planner or manifest recipe constraints as a JSON object."""
    if not isinstance(payload, dict):
        return {}
    return dict(payload)
