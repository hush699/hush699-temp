"""Tests for vendored multimodal judge prompt and target normalization."""

from __future__ import annotations

import unittest

from agents.mm_judge_utils import normalize_judge_output
from agents.prompts.mm_judge_prompt import judge_system_prompt, judge_user_prompt


class MMJudgePromptAndUtilsTest(unittest.TestCase):
    """Validate judge prompt constraints and repair-target selection."""

    def test_prompt_requires_evidence_values_in_suggestions(self) -> None:
        """Prompt should ask judge to preserve concrete accepted evidence values."""
        self.assertIn("include the exact values from that evidence", judge_system_prompt)
        self.assertIn("set `<series_or_category>` to `<selected_hex>`", judge_system_prompt)
        self.assertIn("using only the exact `selected_hex` values from the provided color evidence", judge_system_prompt)
        self.assertIn("<series_or_category_1>` -> `<selected_hex_1>", judge_system_prompt)
        self.assertIn("`selected_hex` is the authoritative value", judge_system_prompt)
        self.assertIn("must copy only those exact `selected_hex` values", judge_system_prompt)
        self.assertIn("do not judge those HEX values again", judge_system_prompt)
        self.assertIn("estimate, average, reinterpret, or substitute", judge_system_prompt)
        self.assertIn("copy every `selected_hex` value exactly", judge_system_prompt)
        self.assertIn("never replace some colors with your own visual estimates", judge_system_prompt)
        self.assertIn("must include all `selected_hex` HEX values", judge_system_prompt)
        self.assertIn('Do not omit a HEX value or replace it with a color name such as "teal" or "blue"', judge_system_prompt)
        self.assertIn("the color_consistency suggestion must list every one of those HEX values explicitly", judge_system_prompt)
        self.assertIn("the instruction must enumerate all color evidence `selected_hex` values", judge_system_prompt)
        self.assertIn("do not use color words without the exact HEX value", judge_system_prompt)
        self.assertNotIn("visibly wrong", judge_system_prompt)
        self.assertNotIn("accepted color evidence", judge_system_prompt)
        self.assertNotIn("Demi-Gods and Semi-Devils", judge_system_prompt)
        self.assertNotIn("Notre-Dame de Paris", judge_system_prompt)
        self.assertNotIn("#485888", judge_system_prompt)
        self.assertNotIn("#6888B8", judge_system_prompt)
        self.assertIn("For any axis repair suggestion", judge_system_prompt)
        self.assertIn("required axis name", judge_system_prompt)
        self.assertIn("required axis start", judge_system_prompt)
        self.assertIn("required axis end", judge_system_prompt)
        self.assertIn("tick labels that must be visible after rendering", judge_system_prompt)
        self.assertIn("For axis targets", judge_system_prompt)
        self.assertIn("axis name, axis start, axis end, and rendered tick labels", judge_system_prompt)
        self.assertNotIn("data_encoding and axis_scaling are higher-priority", judge_system_prompt)
        self.assertNotIn("Source priority:", judge_system_prompt)
        self.assertNotIn("Do not output markdown.", judge_system_prompt)
        self.assertNotIn("evidence_consistency: one of", judge_system_prompt)
        self.assertNotIn("confidence: float", judge_system_prompt)
        self.assertNotIn(
            "Accept only when the chart is broadly correct and only minor differences remain",
            judge_system_prompt,
        )

    def test_user_prompt_accepts_only_when_no_code_change_needed(self) -> None:
        """Decision rule should reject when any actionable repair remains."""
        self.assertIn(
            "Accept only when there is no issue that requires any chart code change",
            judge_user_prompt,
        )
        self.assertIn(
            "If any concrete repair target or actionable code change is still needed, reject",
            judge_user_prompt,
        )
        self.assertNotIn(
            "Accept only when the chart is broadly correct and only minor differences remain",
            judge_user_prompt,
        )

    def test_normalize_keeps_repair_targets_without_confidence_gate(self) -> None:
        """Repair targets should no longer require confidence/evidence_consistency fields."""
        raw = {
            "evaluation": {
                "color_consistency": {
                    "status": "fail",
                    "severity": 3,
                    "reason": "Color mismatch.",
                    "suggestion": "Set the series color to #6888B8.",
                    "evidence": "Verified color #6888B8.",
                    "visual_evidence": "Legend marker differs.",
                }
            },
            "repair_targets": [
                {
                    "dimension": "color_consistency",
                    "priority": 1,
                    "instruction": "Set the series color to #6888B8.",
                }
            ],
        }

        normalized = normalize_judge_output(raw)

        self.assertEqual(normalized["repair_targets"][0]["dimension"], "color_consistency")
        self.assertIn("#6888B8", normalized["repair_targets"][0]["instruction"])


if __name__ == "__main__":
    unittest.main()
