"""Tests for EvidenceAgent planner/execution/formatter flow."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from src.modules.evidence_agent import (
    EvidenceAgent,
    EvidenceToolExecutionLoop,
    ExecutionStepModel,
    EvidenceFormatter,
    EvidencePlanner,
)
from src.memory.evidence_memory import EvidenceMemory
from src.schemas.core import (
    EvidenceAgentRequest,
    EvidencePlan,
    EvidencePlanStep,
    EvidencePlannerInput,
    ExecutionStepModelInput,
    ExecutionStepModelOutput,
    GroundingResult,
    ImageContext,
    PlanningConstraints,
    RecipePlanItem,
    ToolExecutionAttempt,
    ToolOutput,
    TriageEvidenceGoal,
    VerifiedToolOutput,
)
from src.schemas.model import CodeGeneratorConfig, ModelRequest, ModelResponse
from src.tools.tool_registry import build_default_tool_registry


class _FakeToolRunner:
    """Fake tool runner with deterministic bbox+ocr payloads."""

    def run(self, request) -> list[ToolOutput]:
        """Return one payload with history paths and a reusable bbox."""
        payload = json.dumps(
            {
                "tool_history_path": str(Path(request.case_dir) / "tool_history" / "tool_bbox_ocr.json"),
                "ocr_tool_history_path": str(Path(request.case_dir) / "tool_history" / "tool_bbox_ocr.json"),
                "grounding_bbox_xyxy_norm": [0.1, 0.2, 0.8, 0.9],
            },
            ensure_ascii=False,
        )
        return [ToolOutput(tool_name="nemotron_bbox_ocr_tool", payload=payload)]


class _FakeToolOutputVerifier:
    """Fake verifier that accepts non-empty payloads."""

    def run(self, tool_outputs: list[ToolOutput]) -> list[VerifiedToolOutput]:
        """Convert non-empty outputs into verified outputs."""
        verified = []
        for output in tool_outputs:
            if output.payload.strip():
                verified.append(
                    VerifiedToolOutput(
                        tool_name=output.tool_name,
                        payload=output.payload,
                        verifier_note="verified_in_mock_mode",
                    )
                )
        return verified


class _RejectingFirstAttemptVerifier:
    """Verifier that rejects first call and accepts second call."""

    def __init__(self) -> None:
        """Initialize internal call counter."""
        self._calls = 0

    def run(self, tool_outputs: list[ToolOutput]) -> list[VerifiedToolOutput]:
        """Reject first verification and accept subsequent ones."""
        self._calls += 1
        if self._calls == 1:
            return []
        output = tool_outputs[0]
        return [
            VerifiedToolOutput(
                tool_name=output.tool_name,
                payload=output.payload,
                verifier_note="verified_on_retry",
            )
        ]


class _FakeExecutionStepModel:
    """Step model stub that supports a single retry plan."""

    def __init__(self) -> None:
        """Initialize invocation counter."""
        self._calls = 0

    def run(self, model_input: ExecutionStepModelInput) -> ExecutionStepModelOutput:
        """Return retry-friendly decisions for testing."""
        self._calls += 1
        if self._calls == 1:
            return ExecutionStepModelOutput(
                tool_name=model_input.step.tool_name,
                tool_args={},
                why="first attempt",
                need_retry=True,
            )
        return ExecutionStepModelOutput(
            tool_name=model_input.step.tool_name,
            tool_args={},
            why="retry attempt",
            need_retry=False,
        )


class _AlwaysRetryStepModel:
    """Step model stub that always requests another retry."""

    def run(self, model_input: ExecutionStepModelInput) -> ExecutionStepModelOutput:
        """Return deterministic decision with retry enabled."""
        return ExecutionStepModelOutput(
            tool_name=model_input.step.tool_name,
            tool_args={},
            why="always retry",
            need_retry=True,
        )


class _AlwaysRejectVerifier:
    """Verifier stub that rejects all tool outputs."""

    def run(self, tool_outputs: list[ToolOutput]) -> list[VerifiedToolOutput]:
        """Always return empty accepted outputs."""
        return []


class _FailIfCalledStepModel:
    """Step model stub that fails immediately when invoked."""

    model_enabled = False
    model_client = None

    def run(self, model_input: ExecutionStepModelInput) -> ExecutionStepModelOutput:
        """Raise to ensure preparation tools bypass model invocation."""
        raise AssertionError("ExecutionStepModel should not be called for preparation tools")


class _FailingNoRetryStepModel:
    """Step model stub that emits one failing decision with no retry."""

    def run(self, model_input: ExecutionStepModelInput) -> ExecutionStepModelOutput:
        """Return empty args and disable retry to force one failed attempt."""
        return ExecutionStepModelOutput(
            tool_name=model_input.step.tool_name,
            tool_args={},
            why="forced failure for strict-stop test",
            need_retry=False,
        )


class _AxisSemanticOnlyStepModel:
    """Step model stub returning axis semantic args only (no runtime paths)."""

    def run(self, model_input: ExecutionStepModelInput) -> ExecutionStepModelOutput:
        """Return axis semantic arguments without image/output/history paths."""
        return ExecutionStepModelOutput(
            tool_name=model_input.step.tool_name,
            tool_args={
                "axis": "y",
                "target_role": "range_estimation",
                "probe_values": [10.0, 15.0, 20.0],
            },
            why="semantic-axis-args-only",
            need_retry=False,
        )


class _SegmentBboxOnlyStepModel:
    """Step model stub returning segment bbox only (no runtime paths)."""

    def run(self, model_input: ExecutionStepModelInput) -> ExecutionStepModelOutput:
        """Return only bbox args for segment tool."""
        return ExecutionStepModelOutput(
            tool_name=model_input.step.tool_name,
            tool_args={
                "bbox_xyxy_norm": [0.2, 0.3, 0.6, 0.8],
            },
            why="bbox-only-segment-args",
            need_retry=False,
        )


class _SegmentThenVerifyStepModel:
    """Step model stub for segment+verify chain tests."""

    def run(self, model_input: ExecutionStepModelInput) -> ExecutionStepModelOutput:
        """Return bbox for segment and runtime-injected args for verify."""
        if model_input.step.tool_name == "segment_from_bbox":
            return ExecutionStepModelOutput(
                tool_name="segment_from_bbox",
                tool_args={"bbox_xyxy_norm": [0.2, 0.3, 0.6, 0.8]},
                why="initial segment bbox",
                need_retry=False,
            )
        return ExecutionStepModelOutput(
            tool_name="verify_tool",
            tool_args={},
            why="verify with runtime-injected args",
            need_retry=True,
        )


class _FakePlannerModelClient:
    """Fake planner model client returning fixed JSON responses."""

    def __init__(self, content: str) -> None:
        """Store fake planner response payload."""
        self.content = content
        self.last_request: ModelRequest | None = None

    def generate(self, model_request: ModelRequest) -> ModelResponse:
        """Return deterministic planner response."""
        self.last_request = model_request
        return ModelResponse(
            model_name=model_request.model_name,
            content=self.content,
            raw_response=self.content,
        )


@dataclass(slots=True)
class _FakeSegmentResult:
    """Lightweight fake segment output."""

    summary_json_path: str
    mask_path: str
    overlay_path: str
    mask_area_pixels: int
    input_box_xyxy_norm: list[float]


class _FakeSegmentTool:
    """Fake segment tool that writes no files and returns deterministic metadata."""

    def run(self, image_path: str, bbox_xyxy_norm: list[float], output_dir: str, label: str = "segment") -> _FakeSegmentResult:
        """Return deterministic segmentation metadata."""
        return _FakeSegmentResult(
            summary_json_path=str(Path(output_dir) / f"{label}.json"),
            mask_path=str(Path(output_dir) / f"{label}_mask.png"),
            overlay_path=str(Path(output_dir) / f"{label}_overlay.png"),
            mask_area_pixels=42,
            input_box_xyxy_norm=bbox_xyxy_norm,
        )


class _CountingSegmentTool(_FakeSegmentTool):
    """Fake segment tool that records each requested bbox."""

    def __init__(self) -> None:
        """Initialize call recorder."""
        self.requested_boxes: list[list[float]] = []

    def run(self, image_path: str, bbox_xyxy_norm: list[float], output_dir: str, label: str = "segment") -> _FakeSegmentResult:
        """Record requested bbox and return deterministic metadata."""
        self.requested_boxes.append([float(v) for v in bbox_xyxy_norm])
        return super().run(image_path=image_path, bbox_xyxy_norm=bbox_xyxy_norm, output_dir=output_dir, label=label)


class _RefineThenAcceptVerifyTool:
    """Verify tool stub that requests refinement once, then accepts."""

    def __init__(self) -> None:
        """Initialize verify call counter."""
        self.calls = 0

    def run(
        self,
        image_path: str,
        target_description: str,
        current_box_xyxy_norm: list[float],
        mask_path: str,
        overlay_path: str,
        context: dict,
    ) -> dict:
        """Return deterministic two-stage verify responses."""
        self.calls += 1
        if self.calls == 1:
            return {
                "ready_for_next_step": False,
                "needs_refinement": True,
                "confidence": 0.8,
                "reason": "first_verify_requests_refinement",
                "refined_box_xyxy_norm": [0.35, 0.25, 0.7, 0.75],
                "is_match": False,
                "target_description": target_description,
                "image_path": image_path,
                "mask_path": mask_path,
                "overlay_path": overlay_path,
                "context": context,
            }
        return {
            "ready_for_next_step": True,
            "needs_refinement": False,
            "confidence": 0.92,
            "reason": "verify_ready_after_refinement",
            "refined_box_xyxy_norm": current_box_xyxy_norm,
            "is_match": True,
            "target_description": target_description,
            "image_path": image_path,
            "mask_path": mask_path,
            "overlay_path": overlay_path,
            "context": context,
        }


class EvidenceAgentTest(unittest.TestCase):
    """Verify EvidenceAgent internal components operate together."""

    def setUp(self) -> None:
        """Keep execution model disabled in generic tests unless explicitly patched."""
        self._prev_enable_execution_model = os.environ.get("CHARTCRAFT_ENABLE_EXECUTION_MODEL")
        os.environ["CHARTCRAFT_ENABLE_EXECUTION_MODEL"] = "0"

    def tearDown(self) -> None:
        """Restore execution model env override."""
        if self._prev_enable_execution_model is None:
            os.environ.pop("CHARTCRAFT_ENABLE_EXECUTION_MODEL", None)
        else:
            os.environ["CHARTCRAFT_ENABLE_EXECUTION_MODEL"] = self._prev_enable_execution_model

    def _build_agent(self) -> EvidenceAgent:
        """Create an evidence agent with fake execution dependencies."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
        )
        return EvidenceAgent(
            planner=EvidencePlanner(tool_registry=tool_registry),
            execution_loop=loop,
            formatter=EvidenceFormatter(),
            tool_registry=tool_registry,
        )

    def _build_model_planner_agent(self, planner_content: str) -> EvidenceAgent:
        """Create evidence agent with fake model-backed planner enabled."""
        tool_registry = build_default_tool_registry()
        planner = EvidencePlanner(
            tool_registry=tool_registry,
            model_client=_FakePlannerModelClient(planner_content),
            model_name="fake-planner-model",
            temperature=0.0,
        )
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
        )
        return EvidenceAgent(
            planner=planner,
            execution_loop=loop,
            formatter=EvidenceFormatter(),
            tool_registry=tool_registry,
        )

    def test_run_executes_planned_tools_and_formats_records(self) -> None:
        """Tool-assisted route should produce planned attempts and accepted records."""
        module = self._build_agent()
        with tempfile.TemporaryDirectory() as temp_dir:
            request = EvidenceAgentRequest(
                evidence_goal="segment legend region for mismatch evidence",
                triage_route="tool_assisted",
                triage_reason="region-level mismatch",
                issue_summary="legend region may be shifted",
                case_dir=temp_dir,
                png_stem="legend_case",
                triage_artifact_path=str(Path(temp_dir) / "triage_legend_case.json"),
                triage_evidence_goals=[
                    TriageEvidenceGoal(
                        target_ref="legend",
                        evidence_type="Local Region Evidence",
                        reason="segment legend region for mismatch evidence",
                        priority=1,
                    )
                ],
                gt_image_path=str(Path(temp_dir) / "gt.png"),
                generated_image_path=str(Path(temp_dir) / "gen.png"),
                available_tools=["nemotron_bbox_ocr_tool", "segment_from_bbox"],
            )
            result = module.run(request)

            self.assertEqual(result.evidence_goal, request.evidence_goal)
            self.assertIsNotNone(result.evidence_plan)
            self.assertEqual(len(result.evidence_plan.steps), 2)
            self.assertEqual(len(result.evidence_plan.recipes), 1)
            self.assertEqual(len(result.step_attempts), 2)
            self.assertTrue(all(item.recipe_name for item in result.step_attempts))
            self.assertEqual(len(result.evidence_records), 2)
            self.assertTrue(all(item.recipe_name for item in result.evidence_records))
            self.assertEqual(len(result.recipe_results), 1)
            self.assertEqual(len(result.evidence_items), 2)
            self.assertIn("step_success_rate", result.execution_stats)
            artifact = Path(result.evidence_artifact_path)
            self.assertTrue(artifact.exists())
            payload = json.loads(artifact.read_text(encoding="utf-8"))
            self.assertIn("recipes", payload["plan"])
            self.assertIn("recipe_results", payload)
            self.assertEqual(len(payload["plan"]["steps"]), 2)
            self.assertEqual(payload["memory"]["accepted_attempt_count"], 2)
            self.assertIn("execution_stats", payload)

    def test_run_uses_goal_only_fallback_for_judge_only_route(self) -> None:
        """Judge-only route should emit fallback evidence without tool steps."""
        module = self._build_agent()
        with tempfile.TemporaryDirectory() as temp_dir:
            result = module.run(
                EvidenceAgentRequest(
                    evidence_goal="collect bar alignment evidence",
                    triage_route="judge_only",
                    triage_reason="global mismatch",
                    issue_summary="layout mismatch",
                    case_dir=temp_dir,
                    png_stem="bar_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_bar_case.json"),
                )
            )

            self.assertEqual(len(result.step_attempts), 0)
            self.assertEqual(len(result.evidence_records), 1)
            self.assertEqual(
                result.evidence_records[0].source,
                "evidence_formatter:fallback_no_accepted_attempt",
            )
            self.assertEqual(len(result.evidence_items), 1)
            self.assertIn("[goal-only]", result.evidence_items[0].summary)

    def test_planning_constraints_limit_step_count(self) -> None:
        """Planner should respect max_steps when multiple tools are eligible."""
        module = self._build_agent()
        with tempfile.TemporaryDirectory() as temp_dir:
            result = module.run(
                EvidenceAgentRequest(
                    evidence_goal="segment legend region for mismatch evidence",
                    triage_route="tool_assisted",
                    triage_reason="region-level mismatch",
                    issue_summary="legend region may be shifted",
                    case_dir=temp_dir,
                    png_stem="limited_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_limited_case.json"),
                    triage_evidence_goals=[
                        TriageEvidenceGoal(
                            target_ref="legend",
                            evidence_type="Local Region Evidence",
                            reason="segment legend region for mismatch evidence",
                            priority=1,
                        )
                    ],
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["nemotron_bbox_ocr_tool", "segment_from_bbox"],
                    planning_constraints=PlanningConstraints(max_steps=1, max_attempts_per_step=2),
                )
            )
            self.assertEqual(len(result.evidence_plan.steps), 1)
            self.assertEqual(result.evidence_plan.steps[0].tool_name, "nemotron_bbox_ocr_tool")

    def test_planner_outputs_recipe_plan_without_legacy_metadata(self) -> None:
        """Planner output should be recipe-centric without legacy metadata dependencies."""
        module = self._build_agent()
        with tempfile.TemporaryDirectory() as temp_dir:
            result = module.run(
                EvidenceAgentRequest(
                    evidence_goal="segment legend region for mismatch evidence",
                    triage_route="tool_assisted",
                    triage_reason="region-level mismatch",
                    issue_summary="legend region may be shifted",
                    case_dir=temp_dir,
                    png_stem="multi_mode_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_multi_mode_case.json"),
                    triage_evidence_goals=[
                        TriageEvidenceGoal(
                            target_ref="legend",
                            evidence_type="Local Region Evidence",
                            reason="segment legend region for mismatch evidence",
                            priority=1,
                        )
                    ],
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["nemotron_bbox_ocr_tool", "segment_from_bbox"],
                )
            )
            self.assertTrue(result.evidence_plan.recipes)
            self.assertTrue(result.evidence_plan.steps)

    def test_planner_uses_model_output_when_valid_json(self) -> None:
        """Planner should accept valid model JSON output as plan result."""
        model_json = '{"recipes":[{"name":"axis_range_recipe","target_ref":"axis","goal":"find y-axis range"}]}'
        module = self._build_model_planner_agent(model_json)
        with tempfile.TemporaryDirectory() as temp_dir:
            result = module.run(
                EvidenceAgentRequest(
                    evidence_goal="collect evidence",
                    triage_route="tool_assisted",
                    triage_reason="route from triage",
                    issue_summary="legend mismatch",
                    case_dir=temp_dir,
                    png_stem="model_plan_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_model_plan_case.json"),
                    triage_evidence_goals=[
                        TriageEvidenceGoal(
                            target_ref="legend",
                            evidence_type="Series/Object Evidence",
                            reason="legend mismatch",
                            priority=1,
                        )
                    ],
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["nemotron_bbox_ocr_tool", "segment_from_bbox"],
                )
            )
            self.assertEqual(len(result.evidence_plan.recipes), 1)
            self.assertEqual(result.evidence_plan.recipes[0].name, "axis_range_recipe")
            self.assertEqual(len(result.evidence_plan.steps), 1)
            self.assertEqual(result.evidence_plan.steps[0].tool_name, "nemotron_bbox_ocr_tool")

    def test_planner_accepts_multiple_recipes_from_model_output(self) -> None:
        """Planner should compile model `recipes[]` sequentially into one plan."""
        model_json = (
            '{"recipes":['
            '{"name":"axis_range_recipe","target_ref":"axis","goal":"estimate axis"},'
            '{"name":"color_mismatch_recipe","target_ref":"marker","goal":"extract marker color"}'
            ']}'
        )
        module = self._build_model_planner_agent(model_json)
        with tempfile.TemporaryDirectory() as temp_dir:
            result = module.run(
                EvidenceAgentRequest(
                    evidence_goal="collect evidence",
                    triage_route="tool_assisted",
                    triage_reason="route from triage",
                    issue_summary="legend mismatch",
                    case_dir=temp_dir,
                    png_stem="multi_recipe_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_multi_recipe_case.json"),
                    triage_evidence_goals=[
                        TriageEvidenceGoal(
                            target_ref="legend",
                            evidence_type="Series/Object Evidence",
                            reason="legend mismatch",
                            priority=1,
                        )
                    ],
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["nemotron_bbox_ocr_tool", "segment_from_bbox"],
                )
            )
            self.assertEqual(
                [item.name for item in result.evidence_plan.recipes],
                ["axis_range_recipe", "color_mismatch_recipe"],
            )
            self.assertEqual(result.evidence_plan.recipes[0].goal, "estimate axis")
            self.assertEqual(result.evidence_plan.recipes[1].target_ref, "marker")
            self.assertEqual(
                [step.tool_name for step in result.evidence_plan.steps],
                ["nemotron_bbox_ocr_tool", "nemotron_bbox_ocr_tool", "segment_from_bbox"],
            )

    def test_planner_falls_back_when_model_output_invalid(self) -> None:
        """Planner should fallback to deterministic mode on invalid model output."""
        module = self._build_model_planner_agent("not-json")
        with tempfile.TemporaryDirectory() as temp_dir:
            result = module.run(
                EvidenceAgentRequest(
                    evidence_goal="segment region",
                    triage_route="tool_assisted",
                    triage_reason="route from triage",
                    issue_summary="legend mismatch",
                    case_dir=temp_dir,
                    png_stem="model_fallback_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_model_fallback_case.json"),
                    triage_evidence_goals=[
                        TriageEvidenceGoal(
                            target_ref="legend",
                            evidence_type="Local Region Evidence",
                            reason="segment region",
                            priority=1,
                        )
                    ],
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["nemotron_bbox_ocr_tool", "segment_from_bbox"],
                )
            )
            self.assertTrue(result.evidence_plan.recipes)
            self.assertEqual(len(result.evidence_plan.steps), 2)

    def test_planner_auto_model_client_runs_model_path_when_enabled(self) -> None:
        """Planner should run model path when env-enabled and client is auto-initialized."""
        planner_json = '{"recipes":[{"name":"axis_range_recipe","target_ref":"axis","goal":"find y-axis range"}]}'
        fake_client = _FakePlannerModelClient(planner_json)
        with patch("src.modules.evidence_agent.load_planner_model_enabled", return_value=True), patch(
            "src.modules.evidence_agent.load_code_generator_config",
            return_value=CodeGeneratorConfig(
                provider="openai_compatible",
                model_name="fake-default-model",
                api_key="fake-key",
                base_url="https://example.com/v1",
                timeout_seconds=60,
                temperature=0.0,
            ),
        ), patch("src.modules.evidence_agent.load_planner_model_name", return_value="fake-planner-model"), patch(
            "src.modules.evidence_agent.load_planner_temperature",
            return_value=0.0,
        ), patch(
            "src.modules.evidence_agent.OpenAICompatibleModelClient",
            return_value=fake_client,
        ):
            planner = EvidencePlanner(tool_registry=build_default_tool_registry())
            plan = planner.run(
                EvidencePlannerInput(
                    route="tool_assisted",
                    evidence_goals=[
                        TriageEvidenceGoal(
                            target_ref="legend",
                            evidence_type="Series/Object Evidence",
                            reason="legend mismatch",
                            priority=1,
                        )
                    ],
                    available_tools=["nemotron_bbox_ocr_tool", "segment_from_bbox"],
                    tool_registry_specs=[],
                    constraints=PlanningConstraints(max_steps=3, max_attempts_per_step=2, allow_segmentation=True),
                    image_context=ImageContext(),
                )
            )
            self.assertEqual(len(plan.recipes), 1)
            self.assertEqual(plan.recipes[0].name, "axis_range_recipe")

    def test_execution_loop_retries_once_with_error_feedback(self) -> None:
        """Loop should perform at most one retry and record retry stats."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_RejectingFirstAttemptVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
            step_model=_FakeExecutionStepModel(),
        )
        module = EvidenceAgent(
            planner=EvidencePlanner(tool_registry=tool_registry),
            execution_loop=loop,
            formatter=EvidenceFormatter(),
            tool_registry=tool_registry,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            result = module.run(
                EvidenceAgentRequest(
                    evidence_goal="collect bbox and text",
                    triage_route="tool_assisted",
                    triage_reason="need tool evidence",
                    issue_summary="legend mismatch",
                    case_dir=temp_dir,
                    png_stem="retry_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_retry_case.json"),
                    triage_evidence_goals=[
                        TriageEvidenceGoal(
                            target_ref="legend",
                            evidence_type="Series/Object Evidence",
                            reason="collect bbox and text",
                            priority=1,
                        )
                    ],
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["nemotron_bbox_ocr_tool"],
                    planning_constraints=PlanningConstraints(max_steps=1, max_attempts_per_step=2),
                )
            )
            self.assertEqual(len(result.step_attempts), 2)
            self.assertFalse(result.step_attempts[0].accepted)
            self.assertTrue(result.step_attempts[1].accepted)
            self.assertEqual(result.execution_stats["retry_rate"], 1.0)

    def test_execution_loop_honors_requested_max_attempts(self) -> None:
        """Loop should honor requested max_attempts_per_step when retry is always requested."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_AlwaysRejectVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
            step_model=_AlwaysRetryStepModel(),
        )
        module = EvidenceAgent(
            planner=EvidencePlanner(tool_registry=tool_registry),
            execution_loop=loop,
            formatter=EvidenceFormatter(),
            tool_registry=tool_registry,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            result = module.run(
                EvidenceAgentRequest(
                    evidence_goal="collect bbox and text",
                    triage_route="tool_assisted",
                    triage_reason="need tool evidence",
                    issue_summary="legend mismatch",
                    case_dir=temp_dir,
                    png_stem="retry_cap_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_retry_cap_case.json"),
                    triage_evidence_goals=[
                        TriageEvidenceGoal(
                            target_ref="legend",
                            evidence_type="Series/Object Evidence",
                            reason="collect bbox and text",
                            priority=1,
                        )
                    ],
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["nemotron_bbox_ocr_tool"],
                    planning_constraints=PlanningConstraints(max_steps=1, max_attempts_per_step=5),
                )
            )
            self.assertEqual(len(result.step_attempts), 5)
            self.assertFalse(any(item.accepted for item in result.step_attempts))

    def test_execution_loop_strict_stop_halts_after_first_failed_step(self) -> None:
        """Loop should stop remaining steps when strict-stop mode is enabled."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
            step_model=_FailingNoRetryStepModel(),
        )
        plan = EvidencePlan(
            evidence_goal="strict stop demo",
            steps=[
                EvidencePlanStep(
                    step_id="step_fail_segment",
                    tool_name="segment_from_bbox",
                    purpose="force first step failure",
                    target_ref="region",
                    requires_grounding=True,
                ),
                EvidencePlanStep(
                    step_id="step_should_not_run",
                    tool_name="nemotron_bbox_ocr_tool",
                    purpose="would succeed if executed",
                    target_ref="global",
                    requires_grounding=False,
                ),
            ],
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            attempts = loop.run(
                request=EvidenceAgentRequest(
                    evidence_goal="strict stop demo",
                    triage_route="tool_assisted",
                    triage_reason="need tool evidence",
                    issue_summary="strict stop test",
                    case_dir=temp_dir,
                    png_stem="strict_stop_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_strict_stop_case.json"),
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["segment_from_bbox", "nemotron_bbox_ocr_tool"],
                    planning_constraints=PlanningConstraints(max_steps=2, max_attempts_per_step=1),
                ),
                plan=plan,
                memory=EvidenceMemory(),
                stop_on_step_failure=True,
            )
        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0].step_id, "step_fail_segment")
        self.assertFalse(attempts[0].accepted)

    def test_preparation_tool_runs_without_step_model_call(self) -> None:
        """Preparation tools should run locally without invoking step model."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
            step_model=_FailIfCalledStepModel(),
        )
        module = EvidenceAgent(
            planner=EvidencePlanner(tool_registry=tool_registry),
            execution_loop=loop,
            formatter=EvidenceFormatter(),
            tool_registry=tool_registry,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            result = module.run(
                EvidenceAgentRequest(
                    evidence_goal="collect bbox and text",
                    triage_route="tool_assisted",
                    triage_reason="need tool evidence",
                    issue_summary="legend mismatch",
                    case_dir=temp_dir,
                    png_stem="prep_local_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_prep_local_case.json"),
                    triage_evidence_goals=[
                        TriageEvidenceGoal(
                            target_ref="legend",
                            evidence_type="Series/Object Evidence",
                            reason="collect bbox and text",
                            priority=1,
                        )
                    ],
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["nemotron_bbox_ocr_tool"],
                    planning_constraints=PlanningConstraints(max_steps=1, max_attempts_per_step=1),
                )
            )
            self.assertEqual(len(result.step_attempts), 1)
            self.assertTrue(result.step_attempts[0].accepted)
            self.assertEqual(result.step_attempts[0].decision_mode, "local_preparation")

    def test_axis_step_accepts_runtime_injected_paths(self) -> None:
        """Axis step should execute when model returns semantic args without path fields."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
            step_model=_AxisSemanticOnlyStepModel(),
        )
        plan = EvidencePlan(
            evidence_goal="axis runtime injection",
            steps=[
                EvidencePlanStep(
                    step_id="step_prepare",
                    tool_name="nemotron_bbox_ocr_tool",
                    purpose="prepare bbox+ocr",
                    target_ref="global",
                    requires_grounding=False,
                ),
                EvidencePlanStep(
                    step_id="step_axis",
                    tool_name="axis_tool",
                    purpose="analyze axis",
                    target_ref="axis",
                    requires_grounding=False,
                ),
            ],
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            attempts = loop.run(
                request=EvidenceAgentRequest(
                    evidence_goal="axis runtime injection",
                    triage_route="tool_assisted",
                    triage_reason="need axis",
                    issue_summary="axis test",
                    case_dir=temp_dir,
                    png_stem="axis_runtime_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_axis_runtime_case.json"),
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["nemotron_bbox_ocr_tool", "axis_tool"],
                    planning_constraints=PlanningConstraints(max_steps=2, max_attempts_per_step=1),
                ),
                plan=plan,
                memory=EvidenceMemory(),
            )
        self.assertEqual(len(attempts), 2)
        self.assertTrue(attempts[1].accepted)
        self.assertNotIn("image_path", attempts[1].decision_tool_args)
        self.assertNotIn("output_dir", attempts[1].decision_tool_args)
        self.assertNotIn("ocr_tool_history_path", attempts[1].decision_tool_args)

    def test_segment_step_accepts_runtime_injected_paths(self) -> None:
        """Segment step should execute when model returns bbox only and runtime injects paths."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
            step_model=_SegmentBboxOnlyStepModel(),
        )
        plan = EvidencePlan(
            evidence_goal="segment runtime injection",
            steps=[
                EvidencePlanStep(
                    step_id="step_prepare",
                    tool_name="nemotron_bbox_ocr_tool",
                    purpose="prepare bbox+ocr",
                    target_ref="global",
                    requires_grounding=False,
                ),
                EvidencePlanStep(
                    step_id="step_segment",
                    tool_name="segment_from_bbox",
                    purpose="segment selected region",
                    target_ref="region",
                    requires_grounding=True,
                ),
            ],
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            attempts = loop.run(
                request=EvidenceAgentRequest(
                    evidence_goal="segment runtime injection",
                    triage_route="tool_assisted",
                    triage_reason="need segment",
                    issue_summary="segment test",
                    case_dir=temp_dir,
                    png_stem="segment_runtime_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_segment_runtime_case.json"),
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["nemotron_bbox_ocr_tool", "segment_from_bbox"],
                    planning_constraints=PlanningConstraints(max_steps=2, max_attempts_per_step=1),
                ),
                plan=plan,
                memory=EvidenceMemory(),
            )
        self.assertEqual(len(attempts), 2)
        self.assertTrue(attempts[1].accepted)
        self.assertNotIn("image_path", attempts[1].decision_tool_args)
        self.assertNotIn("output_dir", attempts[1].decision_tool_args)
        self.assertNotIn("label", attempts[1].decision_tool_args)

    def test_verify_refinement_triggers_local_segment_rerun(self) -> None:
        """Verify refinement signal should trigger local segment rerun before next verify attempt."""
        tool_registry = build_default_tool_registry()
        segment_tool = _CountingSegmentTool()
        verify_tool = _RefineThenAcceptVerifyTool()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=segment_tool,
            verify_tool=verify_tool,
            tool_registry=tool_registry,
            step_model=_SegmentThenVerifyStepModel(),
        )
        plan = EvidencePlan(
            evidence_goal="verify refinement loop",
            steps=[
                EvidencePlanStep(
                    step_id="step_prepare",
                    tool_name="nemotron_bbox_ocr_tool",
                    purpose="prepare bbox+ocr",
                    target_ref="global",
                    requires_grounding=False,
                ),
                EvidencePlanStep(
                    step_id="step_segment",
                    tool_name="segment_from_bbox",
                    purpose="segment selected region",
                    target_ref="marker",
                    requires_grounding=True,
                ),
                EvidencePlanStep(
                    step_id="step_verify",
                    tool_name="verify_tool",
                    purpose="verify segmented marker",
                    target_ref="marker",
                    requires_grounding=False,
                ),
            ],
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            attempts = loop.run(
                request=EvidenceAgentRequest(
                    evidence_goal="verify refinement loop",
                    triage_route="tool_assisted",
                    triage_reason="need verify loop",
                    issue_summary="verify requests refinement once",
                    case_dir=temp_dir,
                    png_stem="verify_refine_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_verify_refine_case.json"),
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["nemotron_bbox_ocr_tool", "segment_from_bbox", "verify_tool"],
                    planning_constraints=PlanningConstraints(max_steps=3, max_attempts_per_step=3),
                ),
                plan=plan,
                memory=EvidenceMemory(),
            )
        tool_names = [item.tool_name for item in attempts]
        self.assertEqual(
            tool_names,
            ["nemotron_bbox_ocr_tool", "segment_from_bbox", "verify_tool", "segment_from_bbox", "verify_tool"],
        )
        self.assertEqual(len(segment_tool.requested_boxes), 2)
        self.assertEqual(segment_tool.requested_boxes[0], [0.2, 0.3, 0.6, 0.8])
        self.assertEqual(segment_tool.requested_boxes[1], [0.35, 0.25, 0.7, 0.75])
        first_segment_payload = json.loads(attempts[1].payload)
        second_segment_payload = json.loads(attempts[3].payload)
        self.assertIn("step_segment\\attempt_1", first_segment_payload["summary_json_path"])
        self.assertIn("step_segment\\attempt_2", second_segment_payload["summary_json_path"])
        self.assertEqual(attempts[3].decision_mode, "verify_refinement")
        self.assertTrue(attempts[-1].accepted)

    def test_execution_step_model_auto_client_uses_execution_config(self) -> None:
        """ExecutionStepModel should honor execution-specific env config switches."""
        model_json = (
            '{"tool_name":"nemotron_bbox_ocr_tool","tool_args":{"evidence_goal":"x"},'
            '"why":"model output","need_retry":false}'
        )
        fake_client = _FakePlannerModelClient(model_json)
        with patch("src.modules.evidence_agent.load_execution_model_enabled", return_value=True), patch(
            "src.modules.evidence_agent.load_code_generator_config",
            return_value=CodeGeneratorConfig(
                provider="openai_compatible",
                model_name="fake-default-model",
                api_key="fake-key",
                base_url="https://example.com/v1",
                timeout_seconds=60,
                temperature=0.0,
            ),
        ), patch("src.modules.evidence_agent.load_execution_model_name", return_value="fake-exec-model"), patch(
            "src.modules.evidence_agent.load_execution_temperature",
            return_value=0.0,
        ), patch(
            "src.modules.evidence_agent.OpenAICompatibleModelClient",
            return_value=fake_client,
        ):
            model = ExecutionStepModel(tool_registry=build_default_tool_registry())
            output = model.run(
                ExecutionStepModelInput(
                    step=EvidencePlanStep(
                        step_id="s1",
                        tool_name="nemotron_bbox_ocr_tool",
                        purpose="collect",
                        target_ref="legend",
                        requires_grounding=False,
                    ),
                    target_ref="legend",
                    tool_contract={},
                    history=[],
                    last_error="",
                )
            )
            self.assertEqual(output.tool_name, "nemotron_bbox_ocr_tool")
            self.assertEqual(output.why, "model output")

    def test_execution_step_model_axis_fallback_includes_probe_values(self) -> None:
        """Axis fallback should follow V3-style probe candidates for model interaction."""
        model = ExecutionStepModel(tool_registry=build_default_tool_registry())
        output = model.run(
            ExecutionStepModelInput(
                step=EvidencePlanStep(
                    step_id="axis_step",
                    tool_name="axis_tool",
                    purpose="analyze axis scaling",
                    target_ref="axis",
                    requires_grounding=False,
                ),
                target_ref="axis",
                tool_contract={
                    "axis_probe_candidates": [10, 15, 20],
                    "latest_bbox_ocr_payload": {
                        "ocr_tool_history_path": "D:/tmp/tool_bbox_ocr.json"
                    },
                    "runtime_context": {
                        "gt_image_path": "D:/tmp/ref.png",
                        "case_dir": "D:/tmp/case",
                    },
                },
                history=[],
                last_error="",
            )
        )
        self.assertEqual(output.tool_name, "axis_tool")
        self.assertEqual(output.tool_args.get("axis"), "y")
        self.assertEqual(output.tool_args.get("target_role"), "range_estimation")
        self.assertEqual(output.tool_args.get("probe_values"), [10.0, 15.0, 20.0])

    def test_execution_step_model_color_fallback_prefers_distribution_ratio_mode(self) -> None:
        """Color fallback should default to quantized distribution mode and latest segment mask."""
        model = ExecutionStepModel(tool_registry=build_default_tool_registry())
        output = model.run(
            ExecutionStepModelInput(
                step=EvidencePlanStep(
                    step_id="color_step",
                    tool_name="color_tool",
                    purpose="extract target color",
                    target_ref="region",
                    requires_grounding=False,
                ),
                target_ref="region",
                tool_contract={
                    "preferred_color_mode": "distribution_ratio_quantized",
                    "preferred_quantize": True,
                    "preferred_quantize_bin_size": 16,
                    "latest_segment_payload": {
                        "mask_path": "D:/tmp/segment_mask.png"
                    },
                    "runtime_context": {
                        "gt_image_path": "D:/tmp/ref.png",
                    },
                },
                history=[],
                last_error="",
            )
        )
        self.assertEqual(output.tool_name, "color_tool")
        self.assertEqual(output.tool_args.get("mode"), "distribution_ratio_quantized")
        self.assertTrue(output.tool_args.get("quantize"))
        self.assertEqual(output.tool_args.get("quantize_bin_size"), 16)
        self.assertEqual(output.tool_args.get("mask_path"), "D:/tmp/segment_mask.png")

    def test_color_selection_uses_model_hex_when_in_candidates(self) -> None:
        """Color selection should accept model-selected HEX when it exists in candidate list."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
        )
        loop.step_model._model_enabled = True  # noqa: SLF001
        loop.step_model.model_client = _FakePlannerModelClient(  # noqa: SLF001
            '{"selected_hex":"#00007E","why":"closest to target marker"}'
        )
        loop.step_model.model_name = "fake-color-selector"  # noqa: SLF001
        loop._active_recipe_items_by_name = {  # noqa: SLF001
            "color_mismatch_recipe": RecipePlanItem(
                name="color_mismatch_recipe",
                target_ref="marker",
                goal="Extract rightmost blue marker color",
            )
        }
        selection = loop._select_color_hex_for_evidence(  # noqa: SLF001
            step=EvidencePlanStep(
                step_id="color_step",
                tool_name="color_tool",
                purpose="Extract blue marker color",
                target_ref="marker",
                requires_grounding=False,
                recipe_name="color_mismatch_recipe",
            ),
            color_result={
                "color_distribution_hex": [
                    {"hex": "#000080", "ratio": 0.2},
                    {"hex": "#00007E", "ratio": 0.1},
                ]
            },
        )
        self.assertEqual(selection["selected_hex"], "#00007E")
        self.assertEqual(selection["selection_source"], "model")
        self.assertIsNotNone(loop.step_model.model_client.last_request)  # noqa: SLF001
        request_text = str(loop.step_model.model_client.last_request.messages[1].content)  # noqa: SLF001
        self.assertIn("Extract rightmost blue marker color", request_text)
        self.assertIn("recipe_target_ref", request_text)

    def test_color_selection_falls_back_to_top_ratio_when_model_hex_invalid(self) -> None:
        """Color selection should fallback to top-ratio candidate when model picks out-of-list HEX."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
        )
        loop.step_model._model_enabled = True  # noqa: SLF001
        loop.step_model.model_client = _FakePlannerModelClient(  # noqa: SLF001
            '{"selected_hex":"#12AB34","why":"not in list"}'
        )
        loop.step_model.model_name = "fake-color-selector"  # noqa: SLF001
        selection = loop._select_color_hex_for_evidence(  # noqa: SLF001
            step=EvidencePlanStep(
                step_id="color_step",
                tool_name="color_tool",
                purpose="Extract blue marker color",
                target_ref="marker",
                requires_grounding=False,
            ),
            color_result={
                "color_distribution_hex": [
                    {"hex": "#000080", "ratio": 0.2},
                    {"hex": "#00007E", "ratio": 0.1},
                ]
            },
        )
        self.assertEqual(selection["selected_hex"], "#000080")
        self.assertEqual(selection["selection_source"], "fallback_target_aware")

    def test_color_step_runs_local_without_step_model_args(self) -> None:
        """Color step should bypass step-model arg generation and run local dual extraction."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
            step_model=_FailIfCalledStepModel(),
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "ref.png"
            mask_path = Path(temp_dir) / "mask.png"
            overlay_path = Path(temp_dir) / "overlay.png"
            Image.new("RGB", (8, 8), (248, 248, 248)).save(image_path)
            # Put a blue center patch to ensure non-neutral candidates exist.
            rgb = Image.new("RGB", (8, 8), (248, 248, 248))
            pixels = rgb.load()
            for x in range(3, 6):
                for y in range(2, 6):
                    pixels[x, y] = (0, 0, 128)
            rgb.save(image_path)
            Image.new("L", (8, 8), 255).save(mask_path)
            Image.new("RGB", (8, 8), (120, 120, 120)).save(overlay_path)

            memory = EvidenceMemory()
            memory.record_attempt(
                ToolExecutionAttempt(
                    step_id="segment_step",
                    tool_name="segment_from_bbox",
                    purpose="segment marker",
                    attempt_index=1,
                    accepted=True,
                    verifier_note="verified_segment_payload",
                    payload=json.dumps(
                        {
                            "mask_path": str(mask_path),
                            "overlay_path": str(overlay_path),
                            "summary_json_path": str(Path(temp_dir) / "segment.json"),
                            "grounding_bbox_xyxy_norm": [0.2, 0.2, 0.8, 0.8],
                        },
                        ensure_ascii=False,
                    ),
                    recipe_name="color_mismatch_recipe",
                )
            )
            plan = EvidencePlan(
                evidence_goal="Extract rightmost blue marker color",
                recipes=[
                    RecipePlanItem(
                        name="color_mismatch_recipe",
                        target_ref="marker",
                        goal="Extract rightmost blue marker color",
                    )
                ],
                steps=[
                    EvidencePlanStep(
                        step_id="color_step",
                        tool_name="color_tool",
                        purpose="Extract rightmost blue marker color evidence",
                        target_ref="marker",
                        requires_grounding=False,
                        recipe_name="color_mismatch_recipe",
                    )
                ],
            )
            request = EvidenceAgentRequest(
                evidence_goal="Extract rightmost blue marker color",
                triage_route="tool_assisted",
                triage_reason="color mismatch",
                issue_summary="color mismatch",
                case_dir=temp_dir,
                png_stem="color_case",
                triage_artifact_path=str(Path(temp_dir) / "triage_color_case.json"),
                triage_evidence_goals=[],
                gt_image_path=str(image_path),
                generated_image_path=str(image_path),
                planning_constraints=PlanningConstraints(max_steps=1, max_attempts_per_step=1),
            )
            attempts = loop.run(request=request, plan=plan, memory=memory, stop_on_step_failure=True)

        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0].tool_name, "color_tool")
        self.assertEqual(attempts[0].decision_mode, "local_color")
        self.assertTrue(attempts[0].accepted)
        payload = json.loads(attempts[0].payload)
        self.assertIn("extraction_methods", payload)
        self.assertIn("color_candidates", payload)
        self.assertIn("selected_hex", payload)

    def test_execution_model_missing_required_args_fails_step(self) -> None:
        """Model mode should not auto-fill missing required tool args."""
        tool_registry = build_default_tool_registry()
        model_json = (
            '{"tool_name":"segment_from_bbox","tool_args":{},'
            '"why":"missing args","need_retry":false}'
        )
        step_model = ExecutionStepModel(
            tool_registry=tool_registry,
            model_client=_FakePlannerModelClient(model_json),
            model_name="fake-exec-model",
            temperature=0.0,
        )
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
            step_model=step_model,
        )
        module = EvidenceAgent(
            planner=EvidencePlanner(tool_registry=tool_registry),
            execution_loop=loop,
            formatter=EvidenceFormatter(),
            tool_registry=tool_registry,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            result = module.run(
                EvidenceAgentRequest(
                    evidence_goal="segment target region",
                    triage_route="tool_assisted",
                    triage_reason="need model bbox args",
                    issue_summary="segment argument check",
                    case_dir=temp_dir,
                    png_stem="strict_args_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_strict_args_case.json"),
                    triage_evidence_goals=[
                        TriageEvidenceGoal(
                            target_ref="region",
                            evidence_type="Local Region Evidence",
                            reason="segment target region",
                            priority=1,
                        )
                    ],
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["segment_from_bbox"],
                    planning_constraints=PlanningConstraints(max_steps=1, max_attempts_per_step=1),
                )
            )
        self.assertEqual(len(result.step_attempts), 1)
        self.assertFalse(result.step_attempts[0].accepted)
        self.assertIn("missing required model arg", result.step_attempts[0].error)

    def test_axis_context_includes_x_and_y_titles_and_ticks(self) -> None:
        """Axis context extractor should include x_title/x_ticks/y_ticks in compact form."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            ocr_path = Path(temp_dir) / "tool_bbox_ocr.json"
            ocr_payload = {
                "items": [
                    {"label": "chart_title", "box": [0.2, 0.02, 0.8, 0.05], "ocr": {"text": "Demo"}},
                    {"label": "x_title", "box": [0.3, 0.9, 0.7, 0.95], "ocr": {"text": "Category"}},
                    {"label": "y_title", "box": [0.02, 0.3, 0.05, 0.6], "ocr": {"text": "Value"}},
                    {"label": "xlabel", "box": [0.1, 0.8, 0.2, 0.86], "ocr": {"text": "A"}},
                    {"label": "xlabel", "box": [0.3, 0.8, 0.4, 0.86], "ocr": {"text": "B"}},
                    {"label": "y-axis label(s)", "box": [0.05, 0.6, 0.08, 0.65], "ocr": {"text": "10"}},
                    {"label": "ylabel", "box": [0.05, 0.4, 0.08, 0.45], "ocr": {"text": "20"}},
                ]
            }
            ocr_path.write_text(json.dumps(ocr_payload, ensure_ascii=False), encoding="utf-8")
            context = loop._build_axis_context(  # noqa: SLF001
                {"ocr_tool_history_path": str(ocr_path)}
            )
        self.assertEqual(context["chart_title"], "Demo")
        self.assertEqual(context["axes"]["x"]["title"]["text"], "Category")
        self.assertEqual(context["axes"]["y"]["title"]["text"], "Value")
        self.assertEqual(len(context["axes"]["x"]["ticks"]), 2)
        self.assertEqual(len(context["axes"]["y"]["ticks"]), 2)
        self.assertEqual(context["axes"]["y"]["ticks"][0]["value"], 10.0)

    def test_segment_context_keeps_bbox_only_candidates(self) -> None:
        """Segment context should include bbox+text candidates and remove duplicates."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            ocr_path = Path(temp_dir) / "tool_bbox_ocr.json"
            ocr_payload = {
                "items": [
                    {
                        "id": 13,
                        "label": "legend_label",
                        "score": 0.94,
                        "box": [0.1, 0.2, 0.3, 0.4],
                        "orientation": "horizontal",
                        "ocr": {"text": "A"},
                    },
                    {
                        "id": 14,
                        "label": "x_axis_label",
                        "score": 0.88,
                        "box": [0.1, 0.2, 0.3, 0.4],
                        "orientation": "horizontal",
                        "ocr": {"text": "dup"},
                    },
                    {
                        "id": 15,
                        "label": "marker_label",
                        "score": 0.91,
                        "box": [0.5, 0.6, 0.7, 0.8],
                        "orientation": "horizontal",
                        "ocr": {"text": "B"},
                    },
                ]
            }
            ocr_path.write_text(json.dumps(ocr_payload, ensure_ascii=False), encoding="utf-8")
            context = loop._build_segment_context({"ocr_tool_history_path": str(ocr_path)})  # noqa: SLF001

        self.assertIn("candidate_bboxes", context)
        self.assertEqual(len(context["candidate_bboxes"]), 3)
        self.assertEqual(context["candidate_bboxes"][0]["id"], 13)
        self.assertEqual(context["candidate_bboxes"][0]["label"], "legend_label")
        self.assertEqual(context["candidate_bboxes"][0]["box_norm"], [0.1, 0.2, 0.3, 0.4])
        self.assertEqual(context["candidate_bboxes"][0]["text"], "A")
        self.assertEqual(context["candidate_bboxes"][0]["orientation"], "horizontal")
        self.assertEqual(context["candidate_bboxes"][0]["score"], 0.94)

    def test_segment_model_contract_prunes_noise_and_full_image_suggestion(self) -> None:
        """Segment model-visible contract should drop axis noise and full-image fallback bbox."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
        )
        loop.step_model._model_enabled = True  # noqa: SLF001
        loop.step_model.model_client = object()  # noqa: SLF001
        model_contract = loop._build_model_tool_contract(  # noqa: SLF001
            "segment_from_bbox",
            {
                "suggested_bbox_xyxy_norm": [0.0, 0.0, 1.0, 1.0],
                "goal_context": {"goal": "Extract rightmost blue marker color evidence"},
                "segment_context": {"candidate_bboxes": [{"id": "bbox_1", "box_norm": [0.1, 0.2, 0.3, 0.4]}]},
                "axis_context": {"axes": {}},
                "axis_probe_candidates": [10.0, 15.0, 20.0],
                "axis_runtime_injection": {"image_path": "x"},
                "segment_runtime_injection": {"image_path": "x"},
                "latest_segment_payload": {"mask_path": "x"},
                "latest_verify_payload": {"ready_for_next_step": True},
                "runtime_context": {"gt_image_path": "x"},
                "latest_bbox_ocr_payload": {"ocr_tool_history_path": "x"},
                "preferred_color_mode": "dominant",
            },
        )
        self.assertNotIn("suggested_bbox_xyxy_norm", model_contract)
        self.assertIn("segment_context", model_contract)
        self.assertNotIn("axis_context", model_contract)
        self.assertNotIn("axis_probe_candidates", model_contract)
        self.assertNotIn("axis_runtime_injection", model_contract)
        self.assertNotIn("segment_runtime_injection", model_contract)
        self.assertIn("goal_context", model_contract)

    def test_verify_model_contract_uses_semantic_input_only(self) -> None:
        """Verify model-visible contract should hide runtime path keys from input_contract."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
        )
        loop.step_model._model_enabled = True  # noqa: SLF001
        loop.step_model.model_client = object()  # noqa: SLF001
        model_contract = loop._build_model_tool_contract(  # noqa: SLF001
            "verify_tool",
            {
                "input_contract": {
                    "image_path": "string",
                    "target_description": "string",
                    "current_box_xyxy_norm": "list[float]",
                    "mask_path": "string",
                    "overlay_path": "string",
                    "context": "dict",
                },
                "verify_runtime_injection": {"image_path": "D:/tmp/ref.png"},
                "runtime_context": {"gt_image_path": "D:/tmp/ref.png"},
            },
        )
        self.assertIn("input_contract", model_contract)
        self.assertEqual(model_contract["input_contract"], {"context": "dict"})
        self.assertNotIn("verify_runtime_injection", model_contract)
        self.assertNotIn("runtime_context", model_contract)

    def test_color_runtime_injection_overrides_model_paths(self) -> None:
        """Color runtime injection should force local image/mask paths and keep semantic mode."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
        )
        request = EvidenceAgentRequest(
            evidence_goal="extract marker color",
            triage_route="tool_assisted",
            triage_reason="color flow",
            issue_summary="color runtime arg override",
            case_dir="D:/tmp/case",
            png_stem="color_case",
            triage_artifact_path="D:/tmp/case/triage_color_case.json",
            triage_evidence_goals=[],
            gt_image_path="D:/tmp/case/ref.png",
            generated_image_path="D:/tmp/case/ref.png",
            planning_constraints=PlanningConstraints(max_steps=1, max_attempts_per_step=1),
        )
        step = EvidencePlanStep(
            step_id="color_step",
            tool_name="color_tool",
            purpose="Extract marker color",
            target_ref="marker",
            requires_grounding=False,
        )
        decision = ExecutionStepModelOutput(
            tool_name="color_tool",
            tool_args={
                "image_path": "/data/wrong_ref.png",
                "mask_path": "/data/wrong_mask.png",
                "mode": "dominant",
            },
            why="model returned hosted paths",
            need_retry=False,
            decision_mode="model",
        )
        merged = loop._apply_runtime_injection(  # noqa: SLF001
            request=request,
            step=step,
            decision=decision,
            tool_contract={
                "color_runtime_injection": {
                    "image_path": "D:/tmp/case/ref.png",
                    "mask_path": "D:/tmp/case/tool_history/marker_mask.png",
                }
            },
        )
        self.assertEqual(merged.tool_args["image_path"], "D:/tmp/case/ref.png")
        self.assertEqual(merged.tool_args["mask_path"], "D:/tmp/case/tool_history/marker_mask.png")
        self.assertEqual(merged.tool_args["mode"], "dominant")

    def test_verify_runtime_injection_fills_required_args(self) -> None:
        """Verify runtime injection should fill missing required args and enable model judge context."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
        )
        request = EvidenceAgentRequest(
            evidence_goal="verify segmented marker",
            triage_route="tool_assisted",
            triage_reason="verify flow",
            issue_summary="verify runtime arg injection",
            case_dir="D:/tmp/case",
            png_stem="verify_case",
            triage_artifact_path="D:/tmp/case/triage_verify_case.json",
            triage_evidence_goals=[],
            gt_image_path="D:/tmp/case/ref.png",
            generated_image_path="D:/tmp/case/ref.png",
            planning_constraints=PlanningConstraints(max_steps=1, max_attempts_per_step=1),
        )
        step = EvidencePlanStep(
            step_id="verify_step",
            tool_name="verify_tool",
            purpose="Verify marker coverage",
            target_ref="marker",
            requires_grounding=False,
        )
        decision = ExecutionStepModelOutput(
            tool_name="verify_tool",
            tool_args={},
            why="model omitted runtime-owned args",
            need_retry=True,
            decision_mode="model",
        )
        merged = loop._apply_runtime_injection(  # noqa: SLF001
            request=request,
            step=step,
            decision=decision,
            tool_contract={
                "verify_runtime_injection": {
                    "image_path": "D:/tmp/case/ref.png",
                    "target_description": "Verify marker coverage",
                    "current_box_xyxy_norm": [0.6, 0.4, 0.8, 0.7],
                    "mask_path": "D:/tmp/case/tool_history/marker_mask.png",
                    "overlay_path": "D:/tmp/case/tool_history/marker_overlay.png",
                    "context": {
                        "summary_json_path": "D:/tmp/case/tool_history/marker_from_bbox.json",
                        "use_model_judge": True,
                        "spatial_reference": {
                            "candidate_bboxes": [{"text": "legend", "box_norm": [0.7, 0.7, 0.9, 0.8]}],
                            "layout_hints": {"plot_area_hint": [0.1, 0.1, 0.9, 0.8]},
                        },
                    },
                }
            },
        )
        self.assertEqual(merged.tool_args["image_path"], "D:/tmp/case/ref.png")
        self.assertEqual(merged.tool_args["target_description"], "Verify marker coverage")
        self.assertEqual(merged.tool_args["current_box_xyxy_norm"], [0.6, 0.4, 0.8, 0.7])
        self.assertEqual(merged.tool_args["mask_path"], "D:/tmp/case/tool_history/marker_mask.png")
        self.assertEqual(merged.tool_args["overlay_path"], "D:/tmp/case/tool_history/marker_overlay.png")
        self.assertTrue(merged.tool_args["context"]["use_model_judge"])
        self.assertIn("spatial_reference", merged.tool_args["context"])

    def test_build_tool_contract_uses_recipe_goal_in_verify_context(self) -> None:
        """Verify runtime context goal should use recipe-level goal instead of global evidence_goal."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
        )
        loop._active_recipe_items_by_name = {  # noqa: SLF001
            "color_mismatch_recipe": RecipePlanItem(
                name="color_mismatch_recipe",
                target_ref="marker",
                goal="Extract rightmost marker color evidence",
            )
        }
        request = EvidenceAgentRequest(
            evidence_goal="Estimate axis range evidence",
            triage_route="tool_assisted",
            triage_reason="verify flow",
            issue_summary="verify contract should carry recipe goal",
            case_dir="D:/tmp/case",
            png_stem="verify_case",
            triage_artifact_path="D:/tmp/case/triage_verify_case.json",
            triage_evidence_goals=[],
            gt_image_path="D:/tmp/case/ref.png",
            generated_image_path="D:/tmp/case/ref.png",
            planning_constraints=PlanningConstraints(max_steps=1, max_attempts_per_step=1),
        )
        step = EvidencePlanStep(
            step_id="verify_step",
            tool_name="verify_tool",
            purpose="Verify segmented target usability and optionally refine bbox.",
            target_ref="marker",
            requires_grounding=False,
            recipe_name="color_mismatch_recipe",
        )
        contract = loop._build_tool_contract(  # noqa: SLF001
            request=request,
            step=step,
            grounding=GroundingResult(
                status="not_required",
                region_type="none",
                bbox_xyxy_norm=[],
                reason="step_does_not_require_grounding",
            ),
            accepted_attempts=[],
        )
        verify_context = contract["verify_runtime_injection"]["context"]
        self.assertEqual(verify_context["goal"], "Extract rightmost marker color evidence")
        self.assertEqual(verify_context["target_ref"], "marker")
        self.assertEqual(
            contract["verify_runtime_injection"]["target_description"],
            "Extract rightmost marker color evidence",
        )
        self.assertEqual(contract["goal_context"]["goal"], "Extract rightmost marker color evidence")
        self.assertEqual(contract["goal_context"]["recipe_target_ref"], "marker")

    def test_verify_runtime_injection_overrides_model_paths(self) -> None:
        """Verify runtime injection should override model-provided verify paths with local runtime artifacts."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
        )
        request = EvidenceAgentRequest(
            evidence_goal="verify segmented marker",
            triage_route="tool_assisted",
            triage_reason="verify flow",
            issue_summary="verify runtime arg override",
            case_dir="D:/tmp/case",
            png_stem="verify_case",
            triage_artifact_path="D:/tmp/case/triage_verify_case.json",
            triage_evidence_goals=[],
            gt_image_path="D:/tmp/case/ref.png",
            generated_image_path="D:/tmp/case/ref.png",
            planning_constraints=PlanningConstraints(max_steps=1, max_attempts_per_step=1),
        )
        step = EvidencePlanStep(
            step_id="verify_step",
            tool_name="verify_tool",
            purpose="Verify marker coverage",
            target_ref="marker",
            requires_grounding=False,
        )
        decision = ExecutionStepModelOutput(
            tool_name="verify_tool",
            tool_args={
                "image_path": "/data/charts/chart_001.png",
                "target_description": "wrong desc",
                "current_box_xyxy_norm": [0.0, 0.0, 1.0, 1.0],
                "mask_path": "/data/masks/wrong.png",
                "overlay_path": "/data/overlays/wrong.png",
                "context": {"step_id": "model_context"},
            },
            why="model returned hosted paths",
            need_retry=True,
            decision_mode="model",
        )
        merged = loop._apply_runtime_injection(  # noqa: SLF001
            request=request,
            step=step,
            decision=decision,
            tool_contract={
                "verify_runtime_injection": {
                    "image_path": "D:/tmp/case/ref.png",
                    "target_description": "Verify marker coverage",
                    "current_box_xyxy_norm": [0.6, 0.4, 0.8, 0.7],
                    "mask_path": "D:/tmp/case/tool_history/marker_mask.png",
                    "overlay_path": "D:/tmp/case/tool_history/marker_overlay.png",
                    "context": {
                        "summary_json_path": "D:/tmp/case/tool_history/marker_from_bbox.json",
                        "use_model_judge": True,
                        "spatial_reference": {
                            "candidate_bboxes": [{"text": "legend", "box_norm": [0.7, 0.7, 0.9, 0.8]}],
                            "layout_hints": {"plot_area_hint": [0.1, 0.1, 0.9, 0.8]},
                        },
                    },
                }
            },
        )
        self.assertEqual(merged.tool_args["image_path"], "D:/tmp/case/ref.png")
        self.assertEqual(merged.tool_args["target_description"], "Verify marker coverage")
        self.assertEqual(merged.tool_args["current_box_xyxy_norm"], [0.6, 0.4, 0.8, 0.7])
        self.assertEqual(merged.tool_args["mask_path"], "D:/tmp/case/tool_history/marker_mask.png")
        self.assertEqual(merged.tool_args["overlay_path"], "D:/tmp/case/tool_history/marker_overlay.png")
        self.assertEqual(merged.tool_args["context"]["step_id"], "model_context")
        self.assertTrue(merged.tool_args["context"]["use_model_judge"])
        self.assertIn("spatial_reference", merged.tool_args["context"])


if __name__ == "__main__":
    unittest.main()
