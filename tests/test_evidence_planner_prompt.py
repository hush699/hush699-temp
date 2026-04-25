"""Tests for EvidencePlanner prompt construction contracts."""

from __future__ import annotations

import unittest

from src.prompts.evidence_planner_prompt import EvidencePlannerPromptBuilder
from src.schemas.core import (
    EvidencePlannerInput,
    ImageContext,
    PlanningConstraints,
    TriageEvidenceGoal,
)


class EvidencePlannerPromptTest(unittest.TestCase):
    """Verify planner prompt IO schema requirements."""

    def test_prompt_includes_only_planner_relevant_fields(self) -> None:
        """Prompt payload should avoid duplicated goals and non-planner runtime fields."""
        builder = EvidencePlannerPromptBuilder()
        planner_input = EvidencePlannerInput(
            route="tool_assisted",
            evidence_goals=[
                TriageEvidenceGoal(
                    target_ref="legend",
                    evidence_type="Series/Object Evidence",
                    reason="legend mapping is wrong",
                    priority=1,
                )
            ],
            available_tools=["nemotron_bbox_ocr_tool", "segment_from_bbox"],
            tool_registry_specs=[{"name": "nemotron_bbox_ocr_tool"}],
            constraints=PlanningConstraints(max_steps=2, max_attempts_per_step=2, allow_segmentation=True),
            image_context=ImageContext(
                gt_image_path="data/a.png",
                generated_image_path="output/b.png",
                comparison_image_path="output/c.png",
            ),
        )

        messages = builder.build_messages(planner_input)
        self.assertEqual(len(messages), 2)
        self.assertIn("recipes", str(messages[0].content))
        self.assertIn('"name": "axis_range_recipe" | "color_mismatch_recipe"', str(messages[0].content))
        self.assertIn("tool_registry_specs", str(messages[1].content))
        self.assertIn("planning_limits", str(messages[1].content))
        self.assertIn('"evidence_goals"', str(messages[1].content))
        self.assertNotIn('"evidence_goal"', str(messages[1].content))
        self.assertNotIn("max_attempts_per_step", str(messages[1].content))
        self.assertNotIn("image_context", str(messages[1].content))
        self.assertNotIn('"steps"', str(messages[0].content))
        self.assertNotIn("recipe_name", str(messages[0].content))
        self.assertNotIn("recipe_names", str(messages[0].content))
        self.assertNotIn("planner_note", str(messages[0].content))
        self.assertNotIn("resolved_image_mode", str(messages[0].content))


if __name__ == "__main__":
    unittest.main()
