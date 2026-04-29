"""Prompt construction for the evidence planner module."""

from __future__ import annotations

import json

from src.schemas.core import EvidencePlannerInput
from src.schemas.model import ModelMessage


class EvidencePlannerPromptBuilder:
    """Build prompts for model-based evidence planning."""

    def build_messages(self, planner_input: EvidencePlannerInput) -> list[ModelMessage]:
        """Build system and user messages for evidence plan generation."""
        system_prompt = (
            "Select executable evidence recipes from the provided evidence_goals.\n\n"
            "Requirements:\n"
            "- Return recipes in input order.\n"
            "- Default to one recipe for each evidence_goal. If one target_ref explicitly names multiple separable objects, "
            "such as \"Segment A and Segment B\", split that target into multiple independent recipes. Otherwise, keep the "
            "target_ref intact; do not invent unseen targets.\n"
            "- Do not merge or drop evidence_goals because of planning_limits.max_steps. Keep recipe targets logically independent; "
            "budget handling belongs to the upstream system.\n"
            "- Preserve spatial grounding details from target_ref, such as \"upper-right\" or \"bottom x-axis\", and include them in the goal.\n"
            "- Every recipe name must be one of: axis_range_recipe, color_mismatch_recipe.\n"
            "- Each recipe must include independent target_ref and goal.\n"
            "- Return JSON only.\n\n"
            "Output schema:\n"
            "{\n"
            '  "recipes": [\n'
            "    {\n"
            '      "name": "axis_range_recipe" | "color_mismatch_recipe",\n'
            '      "target_ref": "<target reference>",\n'
            '      "goal": "<short executable goal>"\n'
            "    }\n"
            "  ]\n"
            "}\n"
        )

        user_payload = {
            "route": planner_input.route,
            "evidence_goals": [
                {
                    "target_ref": goal.target_ref,
                    "evidence_type": goal.evidence_type,
                    "reason": goal.reason,
                    "priority": goal.priority,
                }
                for goal in planner_input.evidence_goals
            ],
            "available_tools": planner_input.available_tools,
            "tool_registry_specs": planner_input.tool_registry_specs,
            "planning_limits": {
                "max_steps": planner_input.constraints.max_steps,
            },
        }
        user_prompt = (
            "Create an evidence tool plan from the following JSON input.\n"
            f"{json.dumps(user_payload, ensure_ascii=False, indent=2)}"
        )
        return [
            ModelMessage(role="system", content=system_prompt),
            ModelMessage(role="user", content=user_prompt),
        ]
