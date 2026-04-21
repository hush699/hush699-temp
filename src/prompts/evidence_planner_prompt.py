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
            "You are the EvidencePlanner module in a chart-repair pipeline.\n\n"
            "Task:\n"
            "Generate a minimal, executable evidence-collection plan from triage evidence goals.\n\n"
            "Planning requirements:\n"
            "- Use only tools from `available_tools`.\n"
            "- Tool semantics and I/O contracts are defined in `tool_registry_specs`.\n"
            "- Keep plan short and necessary only.\n"
            "- The number of steps must be <= `max_steps`.\n"
            "- Order steps so downstream execution is feasible.\n\n"
            "Output schema:\n"
            "{\n"
            '  "planner_note": "<short string>",\n'
            '  "resolved_image_mode": "single" | "multi_subplot" | "unknown",\n'
            '  "steps": [\n'
            "    {\n"
            '      "step_id": "<string>",\n'
            '      "tool_name": "<tool name>",\n'
            '      "purpose": "<why this step is needed>",\n'
            '      "target_ref": "<target reference>",\n'
            '      "requires_grounding": <true|false>\n'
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
