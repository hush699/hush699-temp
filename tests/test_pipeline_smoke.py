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
from src.schemas.core import GenerationRequest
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

        controller = PipelineController(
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
