"""Smoke and interface tests for the minimal chart repair pipeline."""

import os
import unittest
from dataclasses import fields

import matplotlib.pyplot as plt

from src.execution.code_runner import CodeRunner
from src.execution.model_client import ModelClient
from src.memory.evidence_memory import EvidenceMemory
from src.memory.repair_memory import RepairMemory
from src.modules.code_generator import CodeGenerator
from src.modules.code_repair import CodeRepair
from src.modules.evidence_agent import EvidenceAgent
from src.modules.initial_triage import InitialTriage
from src.modules.post_repair_judge import PostRepairJudge
from src.modules.visual_judge import VisualJudge
from src.pipeline.controller import PipelineController
from src.schemas.core import (
    EvidenceAgentResult,
    EvidencePlan,
    GenerationRequest,
    RecipePlanItem,
    ToolExecutionAttempt,
    VisualJudgeResult,
)
from src.schemas.model import ModelRequest, ModelResponse
from src.tools.tool_runner import ToolRunner
from src.verification.tool_output_verifier import ToolOutputVerifier


class FakeModelClient(ModelClient):
    """Simple fake model client for end-to-end pipeline tests."""

    def generate(self, model_request: ModelRequest) -> ModelResponse:
        """Return deterministic code generation output."""
        script = (
            "import matplotlib.pyplot as plt\n"
            "plt.plot([0, 1], [0, 1])\n"
            "plt.savefig('manual_chart.png', bbox_inches='tight')\n"
        )
        return ModelResponse(
            model_name=model_request.model_name,
            content=(
                '{"generated_code": "import matplotlib.pyplot as plt\\n'
                "plt.plot([0, 1], [0, 1])\\n"
                'plt.savefig(\\"manual_chart.png\\", bbox_inches=\\"tight\\")\\n"}'
            ),
            raw_response="",
        )


class FakeTriageModelClient(ModelClient):
    """Fake triage model client for deterministic routing tests."""

    def generate(self, model_request: ModelRequest) -> ModelResponse:
        """Return a deterministic triage decision."""
        return ModelResponse(
            model_name=model_request.model_name,
            content=(
                '{"route":"judge_only","suspected_failure_type":"style_mismatch",'
                '"reason":"Needs global judging but no extra evidence.",'
                '"evidence_goals":[]}'
            ),
            raw_response="",
        )


class PipelineSmokeTest(unittest.TestCase):
    """Verify the minimal fixed pipeline can run end-to-end."""

    def build_controller(self) -> PipelineController:
        """Build a controller with deterministic local modules for interface tests."""
        return PipelineController(
            code_generator=CodeGenerator(
                model_client=FakeModelClient(),
                model_name="fake-model",
            ),
            code_runner=CodeRunner(),
            initial_triage=InitialTriage(
                model_client=FakeTriageModelClient(),
                model_name="fake-triage-model",
            ),
            tool_runner=ToolRunner(),
            tool_output_verifier=ToolOutputVerifier(),
            evidence_agent=EvidenceAgent(),
            visual_judge=VisualJudge(enable_model=False),
            code_repair=CodeRepair(enable_model=False),
            post_repair_judge=PostRepairJudge(),
            evidence_memory=EvidenceMemory(),
            repair_memory=RepairMemory(),
        )

    def test_pipeline_runs_single_repair_round(self) -> None:
        """Run the fixed pipeline and validate its key contracts."""
        os.makedirs(os.path.join("data", "smoke_dataset"), exist_ok=True)
        figure, axis = plt.subplots(figsize=(1, 1))
        axis.plot([0, 1], [1, 0])
        axis.axis("off")
        figure.savefig(
            os.path.join("data", "smoke_dataset", "quarterly_revenue.png"),
            bbox_inches="tight",
        )
        plt.close(figure)

        controller = self.build_controller()

        result = controller.run(
            GenerationRequest(
                chart_spec="bar chart of quarterly revenue",
                user_goal="show clear quarterly revenue trend",
                dataset_name="smoke_dataset",
                source_png_name="quarterly_revenue.png",
                experiment_name="smoke_exp",
            )
        )

        triage_field_names = {field.name for field in fields(result.triage_result)}
        self.assertNotIn("bbox", triage_field_names)
        self.assertEqual(result.triage_result.route, "judge_only")
        self.assertTrue(result.execution_result.success)
        self.assertTrue(os.path.exists(result.execution_result.rendered_image_path))
        self.assertTrue(os.path.exists(result.execution_result.comparison_image_path))
        self.assertTrue(
            os.path.exists(
                os.path.join(
                    "output",
                    "smoke_exp",
                    "quarterly_revenue",
                    "triage_quarterly_revenue.json",
                )
            )
        )
        self.assertTrue(
            os.path.exists(
                os.path.join(
                    "output",
                    "smoke_exp",
                    "quarterly_revenue",
                    "evidence_quarterly_revenue.json",
                )
            )
        )
        self.assertTrue(
            os.path.exists(
                os.path.join(
                    "output",
                    "smoke_exp",
                    "quarterly_revenue",
                    "visual_judge_input_quarterly_revenue.json",
                )
            )
        )
        self.assertTrue(
            os.path.exists(
                os.path.join(
                    "output",
                    "smoke_exp",
                    "quarterly_revenue",
                    "code_repair_input_quarterly_revenue.json",
                )
            )
        )
        self.assertTrue(result.visual_judge_result.should_repair)
        self.assertIsNotNone(result.repaired_execution_result)
        self.assertTrue(result.repaired_execution_result.success)
        self.assertTrue(
            os.path.exists(result.repaired_execution_result.rendered_image_path)
        )
        self.assertTrue(
            os.path.exists(result.repaired_execution_result.comparison_image_path)
        )
        self.assertTrue(
            os.path.exists(
                os.path.join(
                    "output",
                    "smoke_exp",
                    "quarterly_revenue",
                    "direct_repair_quarterly_revenue_round1.py",
                )
            )
        )
        self.assertTrue(result.post_repair_result.passed)
        self.assertEqual(result.repair_result.new_code, result.generator_output.generated_code)

    def test_controller_rewrites_color_target_with_verified_evidence(self) -> None:
        """Controller should pass exact verified color evidence into CodeRepair targets."""
        controller = self.build_controller()
        visual_result = VisualJudgeResult(
            verdict="reject",
            reasoning="Color mismatch.",
            should_repair=True,
            diagnosis={
                "dimensions": {
                    "color_consistency": {
                        "status": "fail",
                        "severity": 2,
                        "suggestion": "Use visually estimated colors.",
                        "evidence": "visual estimate",
                    }
                }
            },
            repair_targets=[
                {
                    "dimension": "color_consistency",
                    "priority": 1,
                    "instruction": "Use teal and blue colors.",
                }
            ],
        )
        evidence_result = EvidenceAgentResult(
            evidence_goal="color",
            evidence_plan=EvidencePlan(
                evidence_goal="color",
                recipes=[
                    RecipePlanItem(
                        name="color_mismatch_recipe",
                        target_ref="upper-right marker for 'Series A'",
                    ),
                    RecipePlanItem(
                        name="color_mismatch_recipe",
                        target_ref="upper-right marker for 'Series B'",
                    ),
                ],
            ),
            step_attempts=[
                ToolExecutionAttempt(
                    step_id="recipe_1_step_4_color_tool",
                    tool_name="color_tool",
                    purpose="sample color",
                    attempt_index=1,
                    accepted=True,
                    verifier_note="verified_color_payload",
                    payload='{"selected_hex": "#123ABC"}',
                ),
                ToolExecutionAttempt(
                    step_id="recipe_2_step_4_color_tool",
                    tool_name="color_tool",
                    purpose="sample color",
                    attempt_index=1,
                    accepted=True,
                    verifier_note="verified_color_payload",
                    payload='{"selected_hex": "#456DEF"}',
                ),
            ],
            recipe_results=[
                {
                    "recipe_name": "color_mismatch_recipe",
                    "target_ref": "upper-right marker for 'Series A'",
                    "extracted": [
                        {
                            "tool_name": "color_tool",
                            "payload": {"selected_hex": "#123ABC"},
                        },
                        {
                            "tool_name": "color_tool",
                            "payload": {"selected_hex": "#999999"},
                        }
                    ],
                },
                {
                    "recipe_name": "color_mismatch_recipe",
                    "target_ref": "upper-right marker for 'Series B'",
                    "extracted": [
                        {
                            "tool_name": "color_tool",
                            "payload": '{"selected_hex": "#456DEF"}',
                        },
                        {
                            "tool_name": "color_tool",
                            "payload": '{"selected_hex": "#888888"}',
                        }
                    ],
                },
            ],
        )

        merged = controller._merge_verified_evidence_for_repair(
            visual_judge_result=visual_result,
            evidence_result=evidence_result,
        )

        target = merged.repair_targets[0]
        self.assertTrue(target["use_verified_color_evidence"])
        self.assertIn("Series A -> #123ABC", target["instruction"])
        self.assertIn("Series B -> #456DEF", target["instruction"])
        self.assertNotIn("#999999", target["instruction"])
        self.assertNotIn("#888888", target["instruction"])
        self.assertNotIn("teal", target["instruction"])
        self.assertEqual(
            target["verified_color_evidence"],
            [
                {"series": "Series A", "selected_hex": "#123ABC"},
                {"series": "Series B", "selected_hex": "#456DEF"},
            ],
        )
        color_dimension = merged.diagnosis["dimensions"]["color_consistency"]
        self.assertEqual(color_dimension["suggestion"], target["instruction"])
        self.assertEqual(
            color_dimension["evidence"]["verified_color_evidence"],
            target["verified_color_evidence"],
        )


class InterfaceSeparationTest(unittest.TestCase):
    """Validate architectural separations in the minimal scaffold."""

    def test_memories_are_separate(self) -> None:
        """Ensure evidence and repair memory do not share storage."""
        evidence_memory = EvidenceMemory()
        repair_memory = RepairMemory()

        self.assertEqual(evidence_memory.read_all(), [])
        self.assertEqual(repair_memory.read_all(), [])


if __name__ == "__main__":
    unittest.main()
