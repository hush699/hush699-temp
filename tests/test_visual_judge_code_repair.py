"""Tests for model-backed visual judge and code repair adapters."""

from __future__ import annotations

import unittest
from pathlib import Path

from src.modules.code_repair import CodeRepair
from src.modules.visual_judge import VisualJudge
from agents.prompts.mm_repair_prompt import repair_system_prompt
from src.schemas.core import (
    CodeExecutionResult,
    CodeGeneratorOutput,
    CodeRepairRequest,
    EvidenceAgentResult,
    InitialTriageResult,
    VisualJudgeRequest,
)


class FakeJudgeAgent:
    """Fake multimodal judge with the same shape as `MMJudgeAgent`."""

    def __init__(self) -> None:
        """Track the last call for assertions."""
        self.last_call = None

    def act(self, reference_image_path, generated_image_path, objective_evidence_json=None):
        """Return a deterministic normalized judge response."""
        self.last_call = (
            reference_image_path,
            generated_image_path,
            objective_evidence_json,
        )
        normalized = {
            "overall_decision": "reject",
            "global_summary": "The y-axis range is incorrect.",
            "repair_targets": [
                {
                    "dimension": "axis_scaling",
                    "priority": 1,
                    "instruction": "Set the y-axis range to 0-100.",
                }
            ],
            "dimensions": {},
        }
        return "system", "user", '{"overall_decision":"reject"}', normalized


class FakeAcceptWithTargetsJudgeAgent:
    """Fake judge that emits the contradictory accept-with-targets shape."""

    def act(self, reference_image_path, generated_image_path, objective_evidence_json=None):
        """Return accept plus repair targets to exercise local normalization."""
        normalized = {
            "overall_decision": "accept",
            "global_summary": "Mostly correct but still needs a color edit.",
            "repair_targets": [
                {
                    "dimension": "color_consistency",
                    "priority": 1,
                    "instruction": "Set Series A to #123ABC.",
                }
            ],
            "dimensions": {},
        }
        return "system", "user", '{"overall_decision":"accept"}', normalized


class FakeRepairAgent:
    """Fake revision agent with the same methods used by `CodeRepair`."""

    def __init__(self) -> None:
        """Track prompt inputs for assertions."""
        self.last_judge_json = None

    def revision_prompt_assembler(
        self,
        code,
        judge_json=None,
        execution_status="success",
        traceback_or_none="None",
    ):
        """Return a deterministic repair prompt."""
        self.last_judge_json = judge_json
        return f"repair this:\n{code}", "repair system"

    def t2t_generate(self, prompt, system_prompt="You are a helpful assistant.", temperature=None):
        """Return fenced repaired code."""
        return "```python\nprint('repaired')\n```"


def build_request_parts():
    """Build reusable schema instances for adapter tests."""
    generator_output = CodeGeneratorOutput(
        generated_code="print('original')\n",
        saved_code_path="output/test/direct_case.py",
        source_image_path="data/ref.png",
    )
    execution_result = CodeExecutionResult(
        success=True,
        rendered_image_path="output/test/direct_case.png",
        comparison_image_path="output/test/comparison_case.png",
        stdout="",
        stderr="",
        return_code=0,
    )
    triage_result = InitialTriageResult(
        route="judge_only",
        reason="Needs judging.",
        issue_summary="Possible axis issue.",
        evidence_goal="No tool evidence requested.",
        suspected_failure_mode="axis_scaling",
    )
    evidence_result = EvidenceAgentResult(evidence_goal="No tool evidence requested.")
    return generator_output, execution_result, triage_result, evidence_result


class VisualJudgeCodeRepairTest(unittest.TestCase):
    """Validate adapter input and output contracts."""

    def test_repair_prompt_requires_axis_ticks_decoupled_from_data_groups(self) -> None:
        """CodeRepair prompt should prevent axis tick labels from being bound to data groups."""
        self.assertIn("Axis tick labels are sometimes independent from the data groups", repair_system_prompt)
        self.assertIn("Do not assume that four visible axis tick labels means there must be four data groups", repair_system_prompt)
        self.assertIn("decouple them", repair_system_prompt)
        self.assertIn("ensure tick locations and tick labels have matching lengths", repair_system_prompt)
        self.assertIn("Never create a mismatch such as three tick locations with four tick labels", repair_system_prompt)
        self.assertIn("inspect whether plotted data positions are already correctly bound", repair_system_prompt)
        self.assertIn("Axis-range edits can severely break a chart", repair_system_prompt)
        self.assertIn("preserve the existing `x`, `y`, category, and data arrays", repair_system_prompt)
        self.assertIn("implement the axis repair only with axis limits, tick locations, and tick labels", repair_system_prompt)
        self.assertIn("fix only the minimal position mapping", repair_system_prompt)

    def test_visual_judge_maps_mm_judge_output_to_schema(self) -> None:
        """VisualJudge should expose normalized judge output as repair-ready schema."""
        generator_output, execution_result, triage_result, evidence_result = build_request_parts()
        fake_agent = FakeJudgeAgent()
        result = VisualJudge(judge_agent=fake_agent).run(
            VisualJudgeRequest(
                generator_output=generator_output,
                execution_result=execution_result,
                triage_result=triage_result,
                evidence_result=evidence_result,
            )
        )

        self.assertEqual(result.verdict, "reject")
        self.assertTrue(result.should_repair)
        self.assertEqual(result.repair_targets[0]["dimension"], "axis_scaling")
        self.assertEqual(fake_agent.last_call[0], "data/ref.png")
        self.assertEqual(fake_agent.last_call[1], "output/test/direct_case.png")
        self.assertTrue(Path("output/test/visual_judge_input_case.json").exists())

    def test_visual_judge_forces_repair_when_targets_are_non_empty(self) -> None:
        """Non-empty repair targets should override contradictory accept decisions."""
        generator_output, execution_result, triage_result, evidence_result = build_request_parts()
        result = VisualJudge(judge_agent=FakeAcceptWithTargetsJudgeAgent()).run(
            VisualJudgeRequest(
                generator_output=generator_output,
                execution_result=execution_result,
                triage_result=triage_result,
                evidence_result=evidence_result,
            )
        )

        self.assertEqual(result.verdict, "reject")
        self.assertTrue(result.should_repair)
        self.assertEqual(result.diagnosis["overall_decision"], "reject")
        self.assertEqual(result.diagnosis["decision_source"], "repair_targets_override")
        self.assertEqual(result.repair_targets[0]["dimension"], "color_consistency")

    def test_code_repair_uses_judge_json_and_returns_only_code(self) -> None:
        """CodeRepair should call revision agent without executing repaired code."""
        generator_output, execution_result, triage_result, evidence_result = build_request_parts()
        visual_result = VisualJudge(judge_agent=FakeJudgeAgent()).run(
            VisualJudgeRequest(
                generator_output=generator_output,
                execution_result=execution_result,
                triage_result=triage_result,
                evidence_result=evidence_result,
            )
        )
        fake_repair_agent = FakeRepairAgent()
        repair_result = CodeRepair(repair_agent=fake_repair_agent).run(
            CodeRepairRequest(
                generator_output=generator_output,
                execution_result=execution_result,
                visual_judge_result=visual_result,
            )
        )

        self.assertEqual(repair_result.new_code, "print('repaired')\n")
        self.assertEqual(
            fake_repair_agent.last_judge_json["repair_targets"][0]["dimension"],
            "axis_scaling",
        )
        self.assertIn("Set the y-axis range", repair_result.repair_proposal.change_summary)


if __name__ == "__main__":
    unittest.main()
