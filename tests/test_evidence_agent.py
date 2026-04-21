"""Tests for EvidenceAgent planner/execution/formatter flow."""

from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

from src.modules.evidence_agent import (
    EvidenceAgent,
    EvidenceToolExecutionLoop,
    EvidenceFormatter,
    EvidencePlanner,
)
from src.schemas.core import (
    EvidenceAgentRequest,
    EvidencePlannerInput,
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
            artifact = Path(result.evidence_artifact_path)
            self.assertTrue(artifact.exists())
            payload = json.loads(artifact.read_text(encoding="utf-8"))
            self.assertEqual(len(payload["plan"]["steps"]), 2)
            self.assertEqual(payload["memory"]["accepted_attempt_count"], 2)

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


if __name__ == "__main__":
    unittest.main()
