"""Tests for EvidenceAgent planner/execution/formatter flow."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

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
    ImageContext,
    PlanningConstraints,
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
                "target_role": "min",
                "probe_values": [10.0, 15.0, 20.0],
            },
            why="semantic-axis-args-only",
            need_retry=False,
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
            self.assertEqual(len(result.step_attempts), 2)
            self.assertEqual(len(result.evidence_records), 2)
            self.assertEqual(len(result.evidence_items), 2)
            self.assertIn("step_success_rate", result.execution_stats)
            artifact = Path(result.evidence_artifact_path)
            self.assertTrue(artifact.exists())
            payload = json.loads(artifact.read_text(encoding="utf-8"))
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

    def test_planner_uses_unknown_when_image_mode_missing(self) -> None:
        """Planner should default to unknown before model planner output is wired."""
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
            self.assertEqual(result.evidence_plan.resolved_image_mode, "unknown")

    def test_planner_uses_model_output_when_valid_json(self) -> None:
        """Planner should accept valid model JSON output as plan result."""
        model_json = (
            '{"planner_note":"model_plan","resolved_image_mode":"single","steps":'
            '[{"step_id":"step_1","tool_name":"nemotron_bbox_ocr_tool","purpose":"collect bbox+ocr",'
            '"target_ref":"legend","requires_grounding":false}]}'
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
            self.assertEqual(result.evidence_plan.planner_note, "model_plan")
            self.assertEqual(result.evidence_plan.resolved_image_mode, "single")
            self.assertEqual(len(result.evidence_plan.steps), 1)
            self.assertEqual(result.evidence_plan.steps[0].tool_name, "nemotron_bbox_ocr_tool")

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
            self.assertIn("planned_", result.evidence_plan.planner_note)
            self.assertEqual(len(result.evidence_plan.steps), 2)

    def test_planner_fallback_appends_legend_after_color(self) -> None:
        """Fallback chain should append legend tool after color when available."""
        planner = EvidencePlanner(tool_registry=build_default_tool_registry())
        plan = planner.run(
            EvidencePlannerInput(
                route="tool_assisted",
                evidence_goals=[
                    TriageEvidenceGoal(
                        target_ref="legend",
                        evidence_type="Local Region Evidence",
                        reason="segment legend and mask colors",
                        priority=1,
                    )
                ],
                available_tools=[
                    "nemotron_bbox_ocr_tool",
                    "segment_from_bbox",
                    "verify_tool",
                    "color_tool",
                    "legend_color_mask_tool",
                ],
                tool_registry_specs=[],
                constraints=PlanningConstraints(max_steps=6, max_attempts_per_step=2),
                image_context=ImageContext(),
            )
        )
        tool_names = [step.tool_name for step in plan.steps]
        self.assertEqual(
            tool_names,
            [
                "nemotron_bbox_ocr_tool",
                "segment_from_bbox",
                "verify_tool",
                "color_tool",
                "legend_color_mask_tool",
            ],
        )

    def test_planner_auto_model_client_runs_model_path_when_enabled(self) -> None:
        """Planner should run model path when env-enabled and client is auto-initialized."""
        planner_json = (
            '{"planner_note":"model_plan","resolved_image_mode":"single","steps":'
            '[{"step_id":"step_1","tool_name":"nemotron_bbox_ocr_tool","purpose":"collect bbox+ocr",'
            '"target_ref":"legend","requires_grounding":false}]}'
        )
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
            self.assertEqual(plan.planner_note, "model_plan")
            self.assertEqual(plan.resolved_image_mode, "single")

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

    def test_execution_loop_caps_attempts_at_three(self) -> None:
        """Loop should cap attempts to three even when retry is always requested."""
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
            self.assertEqual(len(result.step_attempts), 3)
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
            planner_note="test_plan",
            resolved_image_mode="unknown",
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
            planner_note="test_plan",
            resolved_image_mode="unknown",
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
        self.assertEqual(output.tool_args.get("target_role"), "min")
        self.assertEqual(output.tool_args.get("probe_values"), [10.0, 15.0, 20.0])

    def test_execution_step_model_color_fallback_prefers_dominant_mode(self) -> None:
        """Color fallback should default to dominant mode and latest segment mask."""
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
                    "preferred_color_mode": "dominant",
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
        self.assertEqual(output.tool_args.get("mode"), "dominant")
        self.assertEqual(output.tool_args.get("mask_path"), "D:/tmp/segment_mask.png")

    def test_execution_step_model_legend_fallback_uses_selector_inputs(self) -> None:
        """Legend fallback should emit keep-each args from known selector contract fields."""
        model = ExecutionStepModel(tool_registry=build_default_tool_registry())
        output = model.run(
            ExecutionStepModelInput(
                step=EvidencePlanStep(
                    step_id="legend_step",
                    tool_name="legend_color_mask_tool",
                    purpose="mask interfering legend colors",
                    target_ref="region",
                    requires_grounding=False,
                ),
                target_ref="region",
                tool_contract={
                    "legend_target_colors_rgb": [[220, 20, 20], [20, 20, 220]],
                    "legend_target_color_ranges_rgb": [
                        {"low": [0, 0, 180], "high": [60, 60, 255]}
                    ],
                    "legend_color_tolerance": 20.0,
                    "legend_keep_axis": True,
                    "suggested_bbox_xyxy_norm": [0.1, 0.2, 0.9, 0.95],
                    "runtime_context": {
                        "gt_image_path": "D:/tmp/ref.png",
                        "case_dir": "D:/tmp/case",
                    },
                },
                history=[],
                last_error="",
            )
        )
        self.assertEqual(output.tool_name, "legend_color_mask_tool")
        self.assertEqual(output.tool_args.get("target_colors_rgb"), [[220, 20, 20], [20, 20, 220]])
        self.assertEqual(
            output.tool_args.get("target_color_ranges_rgb"),
            [{"low": [0, 0, 180], "high": [60, 60, 255]}],
        )
        self.assertEqual(output.tool_args.get("bbox_xyxy_norm"), [0.1, 0.2, 0.9, 0.95])

    def test_legend_step_fails_with_clear_error_when_selectors_missing(self) -> None:
        """Legend step should fail fast with explicit selector-chain error when no colors exist."""
        tool_registry = build_default_tool_registry()
        loop = EvidenceToolExecutionLoop(
            tool_runner=_FakeToolRunner(),
            tool_output_verifier=_FakeToolOutputVerifier(),
            segment_tool=_FakeSegmentTool(),
            tool_registry=tool_registry,
            step_model=_FailingNoRetryStepModel(),
        )
        plan = EvidencePlan(
            evidence_goal="legend keep-each step",
            planner_note="legend_only_test",
            resolved_image_mode="unknown",
            steps=[
                EvidencePlanStep(
                    step_id="step_legend",
                    tool_name="legend_color_mask_tool",
                    purpose="mask interfering colors in region",
                    target_ref="region",
                    requires_grounding=False,
                ),
            ],
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            attempts = loop.run(
                request=EvidenceAgentRequest(
                    evidence_goal="legend keep-each step",
                    triage_route="tool_assisted",
                    triage_reason="legend mismatch",
                    issue_summary="selector chain test",
                    case_dir=temp_dir,
                    png_stem="legend_selector_case",
                    triage_artifact_path=str(Path(temp_dir) / "triage_legend_selector_case.json"),
                    gt_image_path=str(Path(temp_dir) / "gt.png"),
                    generated_image_path=str(Path(temp_dir) / "gen.png"),
                    available_tools=["legend_color_mask_tool"],
                    planning_constraints=PlanningConstraints(max_steps=1, max_attempts_per_step=1),
                ),
                plan=plan,
                memory=EvidenceMemory(),
                stop_on_step_failure=True,
            )
        self.assertEqual(len(attempts), 1)
        self.assertFalse(attempts[0].accepted)
        self.assertIn("requires at least one color selector", attempts[0].error)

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


if __name__ == "__main__":
    unittest.main()
