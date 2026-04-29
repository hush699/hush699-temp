"""Tests for tool-specific execution step prompt construction."""

from __future__ import annotations

import json
import unittest

from src.prompts.execution_step_prompt import ExecutionStepPromptBuilder
from src.schemas.core import EvidencePlanStep, ExecutionStepModelInput


class ExecutionStepPromptBuilderTest(unittest.TestCase):
    """Validate common + tool-specific prompt composition."""

    def test_segment_prompt_includes_segment_rules_only(self) -> None:
        """Segment prompt should include segment rules and exclude axis-specific guidance."""
        builder = ExecutionStepPromptBuilder()
        model_input = ExecutionStepModelInput(
            step=EvidencePlanStep(
                step_id="s1",
                tool_name="segment_from_bbox",
                purpose="segment target",
                target_ref="region",
                requires_grounding=True,
            ),
            target_ref="region",
            tool_contract={"segment_context": {"candidate_bboxes": []}},
            history=[],
            last_error="",
        )
        messages = builder.build_messages(model_input)
        system_prompt = messages[0].content
        self.assertIn("Tool-specific rules for `segment_from_bbox`:", system_prompt)
        self.assertIn("return bbox_xyxy_norm", system_prompt)
        self.assertIn("candidate_bboxes", system_prompt)
        self.assertNotIn("axis='y'", system_prompt)
        self.assertNotIn("axis_context", system_prompt)
        user_prompt = messages[1].content
        self.assertIn("Infer the target bbox", user_prompt)
        self.assertIn('"goal"', user_prompt)
        self.assertIn('"target_ref"', user_prompt)
        self.assertIn('"candidate_bboxes"', user_prompt)
        self.assertIn('"layout_hints"', user_prompt)
        self.assertNotIn('"history"', user_prompt)

    def test_axis_prompt_includes_axis_rules_only(self) -> None:
        """Axis prompt should include axis rules and exclude segment-specific guidance."""
        builder = ExecutionStepPromptBuilder()
        model_input = ExecutionStepModelInput(
            step=EvidencePlanStep(
                step_id="s2",
                tool_name="axis_tool",
                purpose="analyze axis",
                target_ref="axis",
                requires_grounding=False,
            ),
            target_ref="axis",
            tool_contract={"goal_context": {"goal": "Estimate y-axis start/end"}},
            history=[],
            last_error="",
        )
        messages = builder.build_messages(model_input)
        system_prompt = messages[0].content
        self.assertIn("Tool-specific rules for `axis_tool`:", system_prompt)
        self.assertIn('tool_args MUST include axis ("x" or "y")', system_prompt)
        self.assertIn('target_role ("range_estimation")', system_prompt)
        self.assertIn("probe_values (list[float])", system_prompt)
        self.assertIn("Use the chart image as primary evidence", system_prompt)
        self.assertNotIn("axis='y'", system_prompt)
        self.assertNotIn("axis_context", system_prompt)
        self.assertNotIn("Return bbox_xyxy_norm", system_prompt)
        self.assertNotIn("candidate_bboxes", system_prompt)
        user_prompt = messages[1].content
        self.assertIn("choose probe values", user_prompt)
        self.assertIn('"goal"', user_prompt)
        self.assertIn('"target_ref"', user_prompt)
        self.assertNotIn("axis_context", user_prompt)
        self.assertNotIn("probe_value_candidates", user_prompt)
        self.assertNotIn('"goal_context"', user_prompt)
        self.assertNotIn('"history"', user_prompt)

    def test_common_rules_forbid_runtime_path_fields(self) -> None:
        """Common prompt rules should require semantic-only args from model."""
        builder = ExecutionStepPromptBuilder()
        model_input = ExecutionStepModelInput(
            step=EvidencePlanStep(
                step_id="s4",
                tool_name="verify_tool",
                purpose="verify region",
                target_ref="marker",
                requires_grounding=False,
            ),
            target_ref="marker",
            tool_contract={},
            history=[],
            last_error="",
        )
        messages = builder.build_messages(model_input)
        system_prompt = messages[0].content
        self.assertIn("Decide semantic tool arguments for this step.", system_prompt)
        self.assertIn("Keep tool_args minimal and executable.", system_prompt)
        self.assertNotIn("Include every required key", system_prompt)

    def test_user_payload_remains_structured_json(self) -> None:
        """User prompt should embed one valid JSON payload after the prefix line."""
        builder = ExecutionStepPromptBuilder()
        model_input = ExecutionStepModelInput(
            step=EvidencePlanStep(
                step_id="s3",
                tool_name="color_tool",
                purpose="extract color",
                target_ref="region",
                requires_grounding=False,
            ),
            target_ref="region",
            tool_contract={"latest_segment_payload": {"mask_path": "x"}},
            history=[],
            last_error="",
        )
        messages = builder.build_messages(model_input)
        user_prompt = messages[1].content
        prefix = "Decide tool args for the next single execution step using this JSON input.\n"
        self.assertTrue(user_prompt.startswith(prefix))
        json_part = user_prompt[len(prefix) :]
        payload = json.loads(json_part)
        self.assertEqual(payload["step"]["tool_name"], "color_tool")


if __name__ == "__main__":
    unittest.main()
