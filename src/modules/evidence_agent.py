"""Evidence agent with planner, execution loop, formatter, and memory."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.execution.config import (
    load_code_generator_config,
    load_execution_model_enabled,
    load_execution_model_name,
    load_execution_temperature,
    load_planner_model_enabled,
    load_planner_model_name,
    load_planner_temperature,
)
from src.execution.logging_utils import get_logger, log_kv
from src.execution.model_client import ModelClient, OpenAICompatibleModelClient
from src.memory.evidence_memory import EvidenceMemory
from src.prompts.execution_step_prompt import ExecutionStepPromptBuilder
from src.prompts.evidence_planner_prompt import EvidencePlannerPromptBuilder
from src.schemas.core import (
    EvidenceAgentRequest,
    EvidenceAgentResult,
    EvidenceItem,
    EvidencePlan,
    EvidencePlanStep,
    EvidencePlannerInput,
    EvidenceRecord,
    ExecutionStepHistoryItem,
    ExecutionStepModelInput,
    ExecutionStepModelOutput,
    GroundingRequest,
    GroundingResult,
    ToolExecutionAttempt,
    ToolOutput,
    ToolRunRequest,
    VerifiedToolOutput,
)
from src.schemas.model import ModelRequest
from src.tools.axis_tool import AxisTool
from src.tools.color_tool import ColorTool
from src.tools.legend_color_mask_tool import LegendColorMaskTool
from src.tools.segment_from_bbox import SegmentFromBboxTool
from src.tools.tool_runner import ToolRunner
from src.tools.tool_registry import ToolRegistry, build_default_tool_registry
from src.tools.verify_tool import VerifyTool
from src.verification.tool_output_verifier import ToolOutputVerifier


class EvidencePlanner:
    """Select and order tool steps from one evidence goal."""

    def __init__(
        self,
        tool_registry: ToolRegistry,
        prompt_builder: EvidencePlannerPromptBuilder | None = None,
        model_client: ModelClient | None = None,
        model_name: str | None = None,
        temperature: float | None = None,
    ) -> None:
        """Initialize planner logger."""
        self.logger = get_logger(__name__)
        self.tool_registry = tool_registry
        self.prompt_builder = prompt_builder or EvidencePlannerPromptBuilder()
        self.model_client = model_client
        self.model_name = model_name or ""
        self.temperature = 0.0 if temperature is None else temperature
        self._model_enabled = model_client is not None

        if self.model_client is None:
            try:
                if not load_planner_model_enabled():
                    raise ValueError("CHARTCRAFT_ENABLE_PLANNER_MODEL is disabled")
                config = load_code_generator_config()
                if config.provider != "openai_compatible":
                    raise ValueError(
                        f"Unsupported CHARTCRAFT_MODEL_PROVIDER: {config.provider}"
                    )
                self.model_client = OpenAICompatibleModelClient(
                    api_key=config.api_key,
                    base_url=config.base_url,
                    timeout_seconds=config.timeout_seconds,
                    default_headers=config.default_headers,
                )
                self.model_name = self.model_name or load_planner_model_name()
                self.temperature = temperature if temperature is not None else load_planner_temperature()
                self._model_enabled = True
            except Exception as exc:
                self._model_enabled = False
                log_kv(self.logger, "evidence_planner_model_disabled", reason=str(exc))

    def run(self, planner_input: EvidencePlannerInput) -> EvidencePlan:
        """Build a minimal plan containing tool names and ordered purposes."""
        if self._model_enabled and self.model_client is not None:
            try:
                return self._run_model_planning(planner_input)
            except Exception as exc:
                log_kv(self.logger, "evidence_planner_model_fallback", reason=str(exc))
        return self._run_deterministic_fallback(planner_input)

    def _run_deterministic_fallback(self, planner_input: EvidencePlannerInput) -> EvidencePlan:
        """Fallback planner when model output is unavailable or invalid."""
        resolved_image_mode = "unknown"
        available = set(planner_input.available_tools or self.tool_registry.list_names())
        primary_goal_text = self._select_primary_goal_text(planner_input)
        goal_lower = primary_goal_text.lower()
        wants_axis = any(token in goal_lower for token in ["axis", "tick", "scale", "ylim", "x-axis", "y-axis"])
        wants_segment_chain = any(
            token in goal_lower for token in ["segment", "region", "mask", "legend", "marker", "color"]
        )

        steps: list[EvidencePlanStep] = []
        planner_note = "no tools selected"
        bbox_spec = self.tool_registry.get("nemotron_bbox_ocr_tool")
        if planner_input.route == "tool_assisted" and bbox_spec and bbox_spec.name in available:
            steps.append(
                EvidencePlanStep(
                    step_id="step_1_bbox_ocr",
                    tool_name=bbox_spec.name,
                    purpose=bbox_spec.description,
                    requires_grounding=bbox_spec.requires_grounding,
                )
            )
        axis_spec = self.tool_registry.get("axis_tool")
        if (
            planner_input.route == "tool_assisted"
            and axis_spec
            and axis_spec.name in available
            and wants_axis
        ):
            steps.append(
                EvidencePlanStep(
                    step_id="step_2_axis",
                    tool_name=axis_spec.name,
                    purpose=axis_spec.description,
                    target_ref="axis",
                    requires_grounding=axis_spec.requires_grounding,
                )
            )
        segment_spec = self.tool_registry.get("segment_from_bbox")
        if (
            planner_input.route == "tool_assisted"
            and segment_spec
            and segment_spec.name in available
            and planner_input.constraints.allow_segmentation
            and wants_segment_chain
        ):
            steps.append(
                EvidencePlanStep(
                    step_id="step_3_segment",
                    tool_name=segment_spec.name,
                    purpose=segment_spec.description,
                    target_ref="region",
                    requires_grounding=segment_spec.requires_grounding,
                )
            )
            verify_spec = self.tool_registry.get("verify_tool")
            if verify_spec and verify_spec.name in available:
                steps.append(
                    EvidencePlanStep(
                        step_id="step_4_verify",
                        tool_name=verify_spec.name,
                        purpose=verify_spec.description,
                        target_ref="region",
                        requires_grounding=verify_spec.requires_grounding,
                    )
                )
            color_spec = self.tool_registry.get("color_tool")
            if color_spec and color_spec.name in available:
                steps.append(
                    EvidencePlanStep(
                        step_id="step_5_color",
                        tool_name=color_spec.name,
                        purpose=color_spec.description,
                        target_ref="region",
                        requires_grounding=color_spec.requires_grounding,
                    )
                )
            legend_spec = self.tool_registry.get("legend_color_mask_tool")
            if legend_spec and legend_spec.name in available:
                steps.append(
                    EvidencePlanStep(
                        step_id="step_6_legend",
                        tool_name=legend_spec.name,
                        purpose=legend_spec.description,
                        target_ref="region",
                        requires_grounding=legend_spec.requires_grounding,
                    )
                )
        if steps:
            max_steps = max(1, planner_input.constraints.max_steps)
            steps = steps[:max_steps]
            planner_note = (
                f"planned_{len(steps)}_step(s)_for_route_{planner_input.route}"
                f"_image_mode_{resolved_image_mode}"
            )
        plan = EvidencePlan(
            evidence_goal=primary_goal_text,
            planner_note=planner_note,
            resolved_image_mode=resolved_image_mode,
            steps=steps,
        )
        log_kv(
            self.logger,
            "evidence_planner_completed",
            route=planner_input.route,
            step_count=len(steps),
            planner_note=planner_note,
            planning_mode="deterministic_fallback",
        )
        return plan

    def _run_model_planning(self, planner_input: EvidencePlannerInput) -> EvidencePlan:
        """Run planner through model call and parse strict JSON output."""
        messages = self.prompt_builder.build_messages(planner_input)
        model_request = ModelRequest(
            model_name=self.model_name,
            messages=messages,
            temperature=self.temperature,
        )
        response = self.model_client.generate(model_request)
        plan = self._parse_model_plan_response(planner_input, response.content)
        log_kv(
            self.logger,
            "evidence_planner_completed",
            route=planner_input.route,
            step_count=len(plan.steps),
            planner_note=plan.planner_note,
            planning_mode="model",
            model_name=self.model_name,
        )
        return plan

    def _parse_model_plan_response(
        self,
        planner_input: EvidencePlannerInput,
        content: str,
    ) -> EvidencePlan:
        """Parse model planner JSON into a validated `EvidencePlan`."""
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError("EvidencePlanner model response was not valid JSON") from exc
        if not isinstance(payload, dict):
            raise ValueError("EvidencePlanner model response must be a JSON object")

        planner_note = str(payload.get("planner_note", "")).strip() or "model_plan"
        resolved_image_mode = str(payload.get("resolved_image_mode", "unknown")).strip() or "unknown"
        if resolved_image_mode not in {"single", "multi_subplot", "unknown"}:
            raise ValueError(f"Unsupported resolved_image_mode: {resolved_image_mode}")

        steps_payload = payload.get("steps", [])
        if not isinstance(steps_payload, list):
            raise ValueError("EvidencePlanner steps must be a list")

        allowed_tools = set(planner_input.available_tools or self.tool_registry.list_names())
        validated_steps: list[EvidencePlanStep] = []
        for index, step_item in enumerate(steps_payload, start=1):
            if not isinstance(step_item, dict):
                raise ValueError("Each planner step must be a JSON object")
            tool_name = str(step_item.get("tool_name", "")).strip()
            if not tool_name:
                raise ValueError("Planner step missing tool_name")
            if tool_name not in allowed_tools or self.tool_registry.get(tool_name) is None:
                raise ValueError(f"Planner selected unsupported tool_name: {tool_name}")
            step_id = str(step_item.get("step_id", "")).strip() or f"step_{index}"
            purpose = str(step_item.get("purpose", "")).strip() or "collect evidence"
            target_ref = str(step_item.get("target_ref", "")).strip()
            requires_grounding = bool(step_item.get("requires_grounding", False))
            validated_steps.append(
                EvidencePlanStep(
                    step_id=step_id,
                    tool_name=tool_name,
                    purpose=purpose,
                    target_ref=target_ref,
                    requires_grounding=requires_grounding,
                )
            )

        max_steps = max(1, planner_input.constraints.max_steps)
        validated_steps = validated_steps[:max_steps]
        return EvidencePlan(
            evidence_goal=self._select_primary_goal_text(planner_input),
            planner_note=planner_note,
            resolved_image_mode=resolved_image_mode,
            steps=validated_steps,
        )

    def _select_primary_goal_text(self, planner_input: EvidencePlannerInput) -> str:
        """Select a single primary goal text from triage goals."""
        if planner_input.evidence_goals:
            sorted_goals = sorted(planner_input.evidence_goals, key=lambda goal: goal.priority)
            top = sorted_goals[0]
            return f"{top.evidence_type}: {top.reason}"
        return "No additional evidence goal provided."


class ExecutionStepModel:
    """Generate per-step tool arguments with optional model guidance."""

    def __init__(
        self,
        tool_registry: ToolRegistry,
        prompt_builder: ExecutionStepPromptBuilder | None = None,
        model_client: ModelClient | None = None,
        model_name: str | None = None,
        temperature: float | None = None,
    ) -> None:
        """Initialize the step model and optional model runtime."""
        self.logger = get_logger(__name__)
        self.tool_registry = tool_registry
        self.prompt_builder = prompt_builder or ExecutionStepPromptBuilder()
        self.model_client = model_client
        self.model_name = model_name or ""
        self.temperature = 0.0 if temperature is None else temperature
        self._model_enabled = model_client is not None
        self._model_disable_reason = ""

        if self.model_client is None:
            try:
                if not load_execution_model_enabled():
                    raise ValueError("CHARTCRAFT_ENABLE_EXECUTION_MODEL is disabled")
                config = load_code_generator_config()
                if config.provider != "openai_compatible":
                    raise ValueError(
                        f"Unsupported CHARTCRAFT_MODEL_PROVIDER: {config.provider}"
                    )
                self.model_client = OpenAICompatibleModelClient(
                    api_key=config.api_key,
                    base_url=config.base_url,
                    timeout_seconds=config.timeout_seconds,
                    default_headers=config.default_headers,
                )
                self.model_name = self.model_name or load_execution_model_name()
                self.temperature = (
                    temperature if temperature is not None else load_execution_temperature()
                )
                self._model_enabled = True
            except Exception as exc:
                self._model_enabled = False
                self._model_disable_reason = str(exc)
                log_kv(self.logger, "execution_step_model_disabled", reason=str(exc))

    @property
    def model_enabled(self) -> bool:
        """Return whether model mode is currently enabled and usable."""
        return self._model_enabled and self.model_client is not None

    @property
    def model_disable_reason(self) -> str:
        """Return initialization failure reason when model mode is disabled."""
        return self._model_disable_reason

    def run(self, model_input: ExecutionStepModelInput) -> ExecutionStepModelOutput:
        """Return tool selection + tool args for one execution attempt."""
        if self._model_enabled and self.model_client is not None:
            try:
                return self._run_model(model_input)
            except Exception as exc:
                log_kv(self.logger, "execution_step_model_failed", reason=str(exc))
                raise RuntimeError(f"ExecutionStepModel failed in model mode: {exc}") from exc
        return self._run_deterministic_fallback(model_input)

    def _run_model(self, model_input: ExecutionStepModelInput) -> ExecutionStepModelOutput:
        """Call model and parse strict JSON output for one step."""
        messages = self.prompt_builder.build_messages(model_input)
        model_request = ModelRequest(
            model_name=self.model_name,
            messages=messages,
            temperature=self.temperature,
        )
        response = self.model_client.generate(model_request)
        return self._parse_model_output(model_input, response.content)

    def _parse_model_output(
        self,
        model_input: ExecutionStepModelInput,
        content: str,
    ) -> ExecutionStepModelOutput:
        """Parse and validate model step output."""
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError("ExecutionStepModel response was not valid JSON") from exc
        if not isinstance(payload, dict):
            raise ValueError("ExecutionStepModel response must be a JSON object")
        tool_name = str(payload.get("tool_name", "")).strip() or model_input.step.tool_name
        tool_args = payload.get("tool_args", {})
        if not isinstance(tool_args, dict):
            raise ValueError("ExecutionStepModel tool_args must be an object")
        why = str(payload.get("why", "")).strip() or "model-guided arguments"
        need_retry = bool(payload.get("need_retry", True))
        return ExecutionStepModelOutput(
            tool_name=tool_name,
            tool_args=tool_args,
            why=why,
            need_retry=need_retry,
            decision_mode="model",
            raw_response=content,
        )

    def _run_deterministic_fallback(
        self,
        model_input: ExecutionStepModelInput,
    ) -> ExecutionStepModelOutput:
        """Build deterministic args for currently supported execution tools."""
        step = model_input.step
        contract = model_input.tool_contract
        runtime_context = contract.get("runtime_context", {})
        latest_segment = contract.get("latest_segment_payload", {})
        latest_bbox_ocr = contract.get("latest_bbox_ocr_payload", {})
        if step.tool_name == "nemotron_bbox_ocr_tool":
            tool_args = {
                "evidence_goal": runtime_context.get("evidence_goal", ""),
                "case_dir": runtime_context.get("case_dir", ""),
                "png_stem": runtime_context.get("png_stem", ""),
                "gt_image_path": runtime_context.get("gt_image_path", ""),
                "generated_image_path": runtime_context.get("generated_image_path", ""),
            }
            return ExecutionStepModelOutput(
                tool_name=step.tool_name,
                tool_args=tool_args,
                why="default_bbox_ocr_arguments",
                need_retry=True,
                decision_mode="fallback",
            )
        if step.tool_name == "segment_from_bbox":
            output_dir = str(
                Path(runtime_context.get("case_dir", ""))
                / "tool_history"
                / f"segment_{runtime_context.get('png_stem', 'case')}"
            )
            tool_args = {
                "image_path": runtime_context.get("gt_image_path", ""),
                "bbox_xyxy_norm": contract.get("suggested_bbox_xyxy_norm", [0.0, 0.0, 1.0, 1.0]),
                "output_dir": output_dir,
                "label": step.step_id,
            }
            return ExecutionStepModelOutput(
                tool_name=step.tool_name,
                tool_args=tool_args,
                why="default_segment_arguments_from_grounding",
                need_retry=True,
                decision_mode="fallback",
            )
        if step.tool_name == "axis_tool":
            probe_values = contract.get("axis_probe_candidates", [10.0, 15.0, 20.0])
            if not isinstance(probe_values, list) or not probe_values:
                probe_values = [10.0, 15.0, 20.0]
            tool_args = {
                "image_path": runtime_context.get("gt_image_path", ""),
                "axis": "y",
                "target_role": "min",
                "probe_values": [float(value) for value in probe_values],
                "output_dir": str(Path(runtime_context.get("case_dir", "")) / "tool_history"),
                "ocr_tool_history_path": latest_bbox_ocr.get("ocr_tool_history_path", ""),
            }
            return ExecutionStepModelOutput(
                tool_name=step.tool_name,
                tool_args=tool_args,
                why="default_axis_arguments",
                need_retry=True,
                decision_mode="fallback",
            )
        if step.tool_name == "verify_tool":
            tool_args = {
                "image_path": runtime_context.get("gt_image_path", ""),
                "target_description": step.purpose or model_input.target_ref or "region target",
                "current_box_xyxy_norm": latest_segment.get(
                    "grounding_bbox_xyxy_norm",
                    contract.get("suggested_bbox_xyxy_norm", [0.0, 0.0, 1.0, 1.0]),
                ),
                "mask_path": latest_segment.get("mask_path", ""),
                "overlay_path": latest_segment.get("overlay_path", ""),
                "context": {"purpose": step.purpose},
            }
            return ExecutionStepModelOutput(
                tool_name=step.tool_name,
                tool_args=tool_args,
                why="default_verify_arguments_from_latest_segment",
                need_retry=True,
                decision_mode="fallback",
            )
        if step.tool_name == "color_tool":
            tool_args = {
                "image_path": runtime_context.get("gt_image_path", ""),
                "mask_path": latest_segment.get("mask_path", ""),
                "mode": str(contract.get("preferred_color_mode", "dominant")),
            }
            return ExecutionStepModelOutput(
                tool_name=step.tool_name,
                tool_args=tool_args,
                why="default_color_arguments_from_latest_segment",
                need_retry=False,
                decision_mode="fallback",
            )
        if step.tool_name == "legend_color_mask_tool":
            tool_args = {
                "image_path": runtime_context.get("gt_image_path", ""),
                "bbox_xyxy_norm": contract.get("suggested_bbox_xyxy_norm", [0.0, 0.0, 1.0, 1.0]),
                "output_dir": str(Path(runtime_context.get("case_dir", "")) / "tool_history"),
                "label": step.step_id,
                "target_colors_rgb": contract.get("legend_target_colors_rgb", []),
                "target_color_ranges_rgb": contract.get("legend_target_color_ranges_rgb", []),
                "color_tolerance": float(contract.get("legend_color_tolerance", 20.0)),
                "keep_axis": bool(contract.get("legend_keep_axis", True)),
            }
            return ExecutionStepModelOutput(
                tool_name=step.tool_name,
                tool_args=tool_args,
                why="default_legend_arguments_from_known_or_upstream_colors",
                need_retry=False,
                decision_mode="fallback",
            )
        return ExecutionStepModelOutput(
            tool_name=step.tool_name,
            tool_args={},
            why="unsupported_tool_in_fallback",
            need_retry=False,
            decision_mode="fallback",
        )


class GroundingAdapter:
    """Resolve minimal per-step grounding parameters."""

    def __init__(self) -> None:
        """Initialize adapter logger."""
        self.logger = get_logger(__name__)

    def run(self, request: GroundingRequest) -> GroundingResult:
        """Return normalized bbox grounding for tools that require it."""
        if not request.step.requires_grounding:
            return GroundingResult(
                status="not_required",
                region_type="none",
                bbox_xyxy_norm=[],
                reason="step_does_not_require_grounding",
            )

        for accepted in reversed(request.accepted_attempts):
            payload_json = self._parse_json(accepted.payload)
            if not payload_json:
                continue
            bbox = payload_json.get("grounding_bbox_xyxy_norm")
            if self._is_valid_bbox(bbox):
                return GroundingResult(
                    status="resolved_from_previous_step",
                    region_type="bbox_xyxy_norm",
                    bbox_xyxy_norm=[float(value) for value in bbox],
                    reason=f"reused_from_{accepted.step_id}",
                )

        fallback = [0.0, 0.0, 1.0, 1.0]
        result = GroundingResult(
            status="fallback_full_image",
            region_type="bbox_xyxy_norm",
            bbox_xyxy_norm=fallback,
            reason="no_reusable_bbox_found",
        )
        log_kv(
            self.logger,
            "grounding_adapter_fallback",
            step_id=request.step.step_id,
            reason=result.reason,
        )
        return result

    def _parse_json(self, payload: str) -> dict[str, Any] | None:
        """Parse JSON payload safely."""
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError:
            return None
        if isinstance(parsed, dict):
            return parsed
        return None

    def _is_valid_bbox(self, bbox: Any) -> bool:
        """Validate a normalized xyxy bbox payload."""
        if not isinstance(bbox, list) or len(bbox) != 4:
            return False
        return all(isinstance(value, (int, float)) for value in bbox)


class EvidenceToolExecutionLoop:
    """Run planned steps with grounding, execution, and verification."""

    def __init__(
        self,
        tool_runner: ToolRunner,
        tool_output_verifier: ToolOutputVerifier,
        segment_tool: SegmentFromBboxTool,
        tool_registry: ToolRegistry,
        axis_tool: AxisTool | None = None,
        verify_tool: VerifyTool | None = None,
        color_tool: ColorTool | None = None,
        legend_color_mask_tool: LegendColorMaskTool | None = None,
        step_model: ExecutionStepModel | None = None,
        grounding_adapter: GroundingAdapter | None = None,
        max_attempts_per_step: int = 3,
    ) -> None:
        """Initialize loop dependencies."""
        self.tool_runner = tool_runner
        self.tool_output_verifier = tool_output_verifier
        self.segment_tool = segment_tool
        self.axis_tool = axis_tool or AxisTool()
        self.verify_tool = verify_tool or VerifyTool()
        self.color_tool = color_tool or ColorTool()
        self.legend_color_mask_tool = legend_color_mask_tool or LegendColorMaskTool()
        self.tool_registry = tool_registry
        self.step_model = step_model or ExecutionStepModel(tool_registry=tool_registry)
        self.grounding_adapter = grounding_adapter or GroundingAdapter()
        self.max_attempts_per_step = max_attempts_per_step
        self.logger = get_logger(__name__)
        self.preparation_tools = {"nemotron_bbox_ocr_tool"}

    def run(
        self,
        request: EvidenceAgentRequest,
        plan: EvidencePlan,
        memory: EvidenceMemory,
        stop_on_step_failure: bool = False,
    ) -> list[ToolExecutionAttempt]:
        """Execute steps in order and record attempts."""
        attempts: list[ToolExecutionAttempt] = []
        max_attempts = min(3, max(1, request.planning_constraints.max_attempts_per_step))
        for step in plan.steps:
            step_succeeded = False
            if self._is_preparation_tool(step.tool_name):
                for attempt_index in range(1, max_attempts + 1):
                    attempt = self._run_preparation_attempt(
                        request=request,
                        step=step,
                        attempt_index=attempt_index,
                    )
                    attempts.append(attempt)
                    memory.record_attempt(attempt)
                    if attempt.accepted:
                        step_succeeded = True
                        break
                if stop_on_step_failure and not step_succeeded:
                    log_kv(
                        self.logger,
                        "tool_execution_loop_stopped_on_failed_step",
                        step_id=step.step_id,
                        tool_name=step.tool_name,
                        decision_mode="local_preparation",
                    )
                    break
                continue
            step_history: list[ExecutionStepHistoryItem] = []
            last_error = ""
            for attempt_index in range(1, max_attempts + 1):
                grounding = self.grounding_adapter.run(
                    GroundingRequest(
                        step=step,
                        evidence_goal=request.evidence_goal,
                        gt_image_path=request.gt_image_path,
                        generated_image_path=request.generated_image_path,
                        accepted_attempts=memory.read_accepted_attempts(),
                    )
                )
                tool_contract = self._build_tool_contract(
                    request=request,
                    step=step,
                    grounding=grounding,
                    accepted_attempts=memory.read_accepted_attempts(),
                )
                model_tool_contract = self._build_model_tool_contract(
                    step.tool_name,
                    tool_contract,
                )
                decision = self.step_model.run(
                    ExecutionStepModelInput(
                        step=step,
                        target_ref=step.target_ref or "global",
                        tool_contract=model_tool_contract,
                        history=step_history,
                        last_error=last_error,
                    )
                )
                attempt = self._run_and_verify_attempt(
                    request=request,
                    step=step,
                    attempt_index=attempt_index,
                    decision=decision,
                    tool_contract=tool_contract,
                )
                attempts.append(attempt)
                memory.record_attempt(attempt)
                if attempt.accepted:
                    step_succeeded = True
                    break
                step_history.append(
                    ExecutionStepHistoryItem(
                        attempt_index=attempt.attempt_index,
                        tool_name=attempt.tool_name,
                        accepted=attempt.accepted,
                        verifier_note=attempt.verifier_note,
                        error=attempt.error,
                    )
                )
                last_error = attempt.error or attempt.verifier_note
                if not decision.need_retry:
                    break
            if stop_on_step_failure and not step_succeeded:
                log_kv(
                    self.logger,
                    "tool_execution_loop_stopped_on_failed_step",
                    step_id=step.step_id,
                    tool_name=step.tool_name,
                    decision_mode="model",
                )
                break
        log_kv(
            self.logger,
            "tool_execution_loop_completed",
            step_count=len(plan.steps),
            attempt_count=len(attempts),
        )
        return attempts

    def _is_preparation_tool(self, tool_name: str) -> bool:
        """Return whether a tool is a local preparation step that bypasses model decisions."""
        return tool_name in self.preparation_tools

    def _run_preparation_attempt(
        self,
        request: EvidenceAgentRequest,
        step: EvidencePlanStep,
        attempt_index: int,
    ) -> ToolExecutionAttempt:
        """Execute one preparation tool attempt without model argument generation."""
        if step.tool_name != "nemotron_bbox_ocr_tool":
            return ToolExecutionAttempt(
                step_id=step.step_id,
                tool_name=step.tool_name,
                purpose=step.purpose,
                attempt_index=attempt_index,
                accepted=False,
                verifier_note="tool_execution_error",
                payload="",
                artifact_paths=[],
                error=f"Unsupported preparation tool: {step.tool_name}",
                decision_mode="local_preparation",
                decision_why="preparation_tool_is_executed_locally_without_model",
                decision_tool_name=step.tool_name,
                decision_tool_args={},
                decision_raw_response="",
            )
        args = {
            "evidence_goal": request.evidence_goal,
            "case_dir": request.case_dir,
            "png_stem": request.png_stem,
            "gt_image_path": request.gt_image_path,
            "generated_image_path": request.generated_image_path,
        }
        decision = ExecutionStepModelOutput(
            tool_name=step.tool_name,
            tool_args=args,
            why="preparation_tool_is_executed_locally_without_model",
            need_retry=True,
            decision_mode="local_preparation",
            raw_response="",
        )
        return self._run_and_verify_attempt(
            request=request,
            step=step,
            attempt_index=attempt_index,
            decision=decision,
            tool_contract={},
        )

    def _build_tool_contract(
        self,
        request: EvidenceAgentRequest,
        step: EvidencePlanStep,
        grounding: GroundingResult,
        accepted_attempts: list[ToolExecutionAttempt],
    ) -> dict[str, Any]:
        """Merge registry contracts with per-attempt runtime context."""
        spec = self.tool_registry.get(step.tool_name)
        latest_segment = self._find_latest_segment_payload(accepted_attempts)
        latest_verify = self._find_latest_verify_payload(accepted_attempts)
        latest_bbox_ocr = self._find_latest_bbox_ocr_payload(accepted_attempts)
        latest_color = self._find_latest_color_payload(accepted_attempts)
        latest_getcolor = self._find_latest_getcolor_payload(accepted_attempts)
        refined_bbox = latest_verify.get("refined_box_xyxy_norm", [])
        if not isinstance(refined_bbox, list) or len(refined_bbox) != 4:
            refined_bbox = []
        suggested_bbox = (
            [float(v) for v in refined_bbox]
            if refined_bbox
            else (grounding.bbox_xyxy_norm or [0.0, 0.0, 1.0, 1.0])
        )
        axis_context = self._build_axis_context(latest_bbox_ocr)
        axis_runtime_injection = {
            "image_path": request.gt_image_path,
            "output_dir": str(Path(request.case_dir) / "tool_history"),
            "ocr_tool_history_path": str(latest_bbox_ocr.get("ocr_tool_history_path", "")),
        }
        legend_target_colors_rgb, legend_target_color_ranges_rgb = self._resolve_legend_target_selectors(
            request=request,
            latest_getcolor=latest_getcolor,
            latest_color=latest_color,
        )
        legend_runtime_injection = {
            "image_path": request.gt_image_path,
            "output_dir": str(Path(request.case_dir) / "tool_history"),
            "label": step.step_id,
            "bbox_xyxy_norm": suggested_bbox,
            "target_colors_rgb": legend_target_colors_rgb,
            "target_color_ranges_rgb": legend_target_color_ranges_rgb,
            "color_tolerance": 20.0,
            "keep_axis": True,
        }
        return {
            "input_contract": dict(spec.input_contract) if spec else {},
            "output_contract": dict(spec.output_contract) if spec else {},
            "suggested_bbox_xyxy_norm": suggested_bbox,
            "axis_probe_candidates": [10.0, 15.0, 20.0],
            "axis_context": axis_context,
            "axis_runtime_injection": axis_runtime_injection,
            "preferred_color_mode": "dominant",
            "latest_segment_payload": latest_segment,
            "latest_verify_payload": latest_verify,
            "latest_bbox_ocr_payload": latest_bbox_ocr,
            "latest_color_payload": latest_color,
            "latest_getcolor_payload": latest_getcolor,
            "legend_target_colors_rgb": legend_target_colors_rgb,
            "legend_target_color_ranges_rgb": legend_target_color_ranges_rgb,
            "legend_color_tolerance": 20.0,
            "legend_keep_axis": True,
            "legend_runtime_injection": legend_runtime_injection,
            "runtime_context": {
                "evidence_goal": request.evidence_goal,
                "case_dir": request.case_dir,
                "png_stem": request.png_stem,
                "gt_image_path": request.gt_image_path,
                "generated_image_path": request.generated_image_path,
            },
        }

    def _build_model_tool_contract(
        self,
        tool_name: str,
        tool_contract: dict[str, Any],
    ) -> dict[str, Any]:
        """Build a model-visible contract, hiding runtime-only path fields when possible."""
        model_contract = dict(tool_contract)
        model_enabled = bool(getattr(self.step_model, "model_enabled", True))
        if tool_name == "axis_tool" and model_enabled:
            model_contract.pop("runtime_context", None)
            model_contract.pop("latest_bbox_ocr_payload", None)
            model_contract.pop("axis_runtime_injection", None)
        if tool_name == "legend_color_mask_tool" and model_enabled:
            model_contract.pop("runtime_context", None)
            model_contract.pop("latest_segment_payload", None)
            model_contract.pop("latest_verify_payload", None)
            model_contract.pop("latest_color_payload", None)
            model_contract.pop("latest_getcolor_payload", None)
            model_contract.pop("legend_runtime_injection", None)
        return model_contract

    def _find_latest_segment_payload(
        self,
        accepted_attempts: list[ToolExecutionAttempt],
    ) -> dict[str, Any]:
        """Return latest accepted segment payload if available."""
        for attempt in reversed(accepted_attempts):
            if attempt.tool_name != "segment_from_bbox":
                continue
            try:
                parsed = json.loads(attempt.payload)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
        return {}

    def _find_latest_verify_payload(
        self,
        accepted_attempts: list[ToolExecutionAttempt],
    ) -> dict[str, Any]:
        """Return latest accepted verify payload if available."""
        for attempt in reversed(accepted_attempts):
            if attempt.tool_name != "verify_tool":
                continue
            try:
                parsed = json.loads(attempt.payload)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
        return {}

    def _find_latest_bbox_ocr_payload(
        self,
        accepted_attempts: list[ToolExecutionAttempt],
    ) -> dict[str, Any]:
        """Return latest accepted bbox+ocr payload if available."""
        for attempt in reversed(accepted_attempts):
            if attempt.tool_name != "nemotron_bbox_ocr_tool":
                continue
            try:
                parsed = json.loads(attempt.payload)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
        return {}

    def _find_latest_color_payload(
        self,
        accepted_attempts: list[ToolExecutionAttempt],
    ) -> dict[str, Any]:
        """Return latest accepted color payload if available."""
        for attempt in reversed(accepted_attempts):
            if attempt.tool_name != "color_tool":
                continue
            try:
                parsed = json.loads(attempt.payload)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
        return {}

    def _find_latest_getcolor_payload(
        self,
        accepted_attempts: list[ToolExecutionAttempt],
    ) -> dict[str, Any]:
        """Return latest accepted getcolor-like payload if available."""
        getcolor_like_names = {
            "getcolor_tool",
            "getcolor",
            "color_selector_tool",
            "color_selector",
        }
        for attempt in reversed(accepted_attempts):
            if attempt.tool_name not in getcolor_like_names:
                continue
            try:
                parsed = json.loads(attempt.payload)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
        return {}

    def _resolve_legend_target_selectors(
        self,
        request: EvidenceAgentRequest,
        latest_getcolor: dict[str, Any],
        latest_color: dict[str, Any],
    ) -> tuple[list[list[int]], list[dict[str, list[int]]]]:
        """Resolve legend selectors from getcolor -> request known fields -> color fallback."""
        getcolor_colors = self._extract_selector_colors_from_payload(latest_getcolor)
        getcolor_ranges = self._extract_selector_ranges_from_payload(latest_getcolor)
        if getcolor_colors or getcolor_ranges:
            return getcolor_colors, getcolor_ranges

        known_colors = self._normalize_selector_colors(request.known_target_colors_rgb)
        known_ranges = self._normalize_selector_ranges(request.known_target_color_ranges_rgb)
        if known_colors or known_ranges:
            return known_colors, known_ranges

        dominant_color = self._normalize_selector_colors(latest_color.get("dominant_color_rgb"))
        return dominant_color, []

    def _extract_selector_colors_from_payload(self, payload: dict[str, Any]) -> list[list[int]]:
        """Extract selector colors from a getcolor-like payload."""
        if not payload:
            return []
        color_keys = (
            "target_colors_rgb",
            "known_target_colors_rgb",
            "colors_rgb",
            "colors",
            "selected_colors_rgb",
            "selected_colors",
        )
        single_color_keys = (
            "target_color_rgb",
            "known_target_color_rgb",
            "color_rgb",
            "selected_color_rgb",
        )
        collected: list[list[int]] = []
        for key in color_keys:
            if key in payload:
                collected.extend(self._normalize_selector_colors(payload.get(key)))
        for key in single_color_keys:
            if key in payload:
                collected.extend(self._normalize_selector_colors(payload.get(key)))
        return self._dedupe_selector_colors(collected)

    def _extract_selector_ranges_from_payload(
        self,
        payload: dict[str, Any],
    ) -> list[dict[str, list[int]]]:
        """Extract selector ranges from a getcolor-like payload."""
        if not payload:
            return []
        range_keys = (
            "target_color_ranges_rgb",
            "known_target_color_ranges_rgb",
            "color_ranges_rgb",
            "color_ranges",
            "selected_color_ranges_rgb",
            "selected_color_ranges",
        )
        single_range_keys = (
            "target_color_range_rgb",
            "known_target_color_range_rgb",
            "color_range_rgb",
            "selected_color_range_rgb",
        )
        collected: list[dict[str, list[int]]] = []
        for key in range_keys:
            if key in payload:
                collected.extend(self._normalize_selector_ranges(payload.get(key)))
        for key in single_range_keys:
            if key in payload:
                collected.extend(self._normalize_selector_ranges(payload.get(key)))
        # Support top-level low/high as a single range payload.
        if "low" in payload and "high" in payload:
            collected.extend(self._normalize_selector_ranges(payload))
        return self._dedupe_selector_ranges(collected)

    def _normalize_selector_colors(self, value: Any) -> list[list[int]]:
        """Normalize one or many RGB selectors into list[list[int]]."""
        if value is None:
            return []
        if isinstance(value, list) and len(value) == 3 and all(
            isinstance(channel, (int, float)) for channel in value
        ):
            rgb = self._normalize_rgb_triplet(value)
            return [rgb] if rgb else []
        if not isinstance(value, list):
            return []
        normalized: list[list[int]] = []
        for item in value:
            rgb = self._normalize_rgb_triplet(item)
            if rgb:
                normalized.append(rgb)
        return self._dedupe_selector_colors(normalized)

    def _normalize_selector_ranges(self, value: Any) -> list[dict[str, list[int]]]:
        """Normalize one or many RGB range selectors into list[dict]."""
        if value is None:
            return []
        if isinstance(value, dict):
            normalized = self._normalize_rgb_range(value)
            return [normalized] if normalized else []
        if not isinstance(value, list):
            return []
        normalized_ranges: list[dict[str, list[int]]] = []
        for item in value:
            normalized = self._normalize_rgb_range(item)
            if normalized:
                normalized_ranges.append(normalized)
        return self._dedupe_selector_ranges(normalized_ranges)

    def _normalize_rgb_triplet(self, value: Any) -> list[int] | None:
        """Normalize RGB triplet from flexible numeric payloads."""
        if not isinstance(value, list) or len(value) != 3:
            return None
        normalized: list[int] = []
        for channel in value:
            if not isinstance(channel, (int, float)):
                return None
            channel_int = int(round(float(channel)))
            if channel_int < 0 or channel_int > 255:
                return None
            normalized.append(channel_int)
        return normalized

    def _normalize_rgb_range(self, value: Any) -> dict[str, list[int]] | None:
        """Normalize one RGB range payload with low/high bounds."""
        if not isinstance(value, dict):
            return None
        low = self._normalize_rgb_triplet(value.get("low"))
        high = self._normalize_rgb_triplet(value.get("high"))
        if low is None or high is None:
            return None
        for low_channel, high_channel in zip(low, high):
            if low_channel > high_channel:
                return None
        return {"low": low, "high": high}

    def _dedupe_selector_colors(self, values: list[list[int]]) -> list[list[int]]:
        """Dedupe RGB selectors while preserving order."""
        seen: set[tuple[int, int, int]] = set()
        deduped: list[list[int]] = []
        for color in values:
            if len(color) != 3:
                continue
            key = (int(color[0]), int(color[1]), int(color[2]))
            if key in seen:
                continue
            seen.add(key)
            deduped.append([key[0], key[1], key[2]])
        return deduped

    def _dedupe_selector_ranges(
        self,
        values: list[dict[str, list[int]]],
    ) -> list[dict[str, list[int]]]:
        """Dedupe RGB range selectors while preserving order."""
        seen: set[tuple[tuple[int, int, int], tuple[int, int, int]]] = set()
        deduped: list[dict[str, list[int]]] = []
        for item in values:
            low = item.get("low")
            high = item.get("high")
            if (
                not isinstance(low, list)
                or not isinstance(high, list)
                or len(low) != 3
                or len(high) != 3
            ):
                continue
            key = (
                (int(low[0]), int(low[1]), int(low[2])),
                (int(high[0]), int(high[1]), int(high[2])),
            )
            if key in seen:
                continue
            seen.add(key)
            deduped.append({"low": [*key[0]], "high": [*key[1]]})
        return deduped

    def _build_axis_context(self, latest_bbox_ocr: dict[str, Any]) -> dict[str, Any]:
        """Build a compact axis context for model prompting from bbox+ocr history."""
        ocr_path = str(latest_bbox_ocr.get("ocr_tool_history_path", "")).strip()
        if not ocr_path:
            return self._empty_axis_context()
        path = Path(ocr_path)
        if not path.exists():
            return self._empty_axis_context()
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return self._empty_axis_context()
        if not isinstance(payload, dict):
            return self._empty_axis_context()
        raw_items = payload.get("items", [])
        if not isinstance(raw_items, list):
            return self._empty_axis_context()

        chart_title = ""
        x_title: dict[str, Any] = {}
        y_title: dict[str, Any] = {}
        x_labels: list[dict[str, Any]] = []
        x_ticks: list[dict[str, Any]] = []
        y_ticks: list[dict[str, Any]] = []

        for raw in raw_items:
            if not isinstance(raw, dict):
                continue
            label = self._normalize_text_component_label(str(raw.get("label", "")))
            text = self._extract_ocr_text(raw)
            box_norm = self._extract_norm_box(raw)
            if label == "chart_title" and text and not chart_title:
                chart_title = text
                continue
            if label == "x_axis_title" and text and not x_title:
                x_title = {"text": text, "box_norm": box_norm}
                continue
            if label == "y_axis_title" and text and not y_title:
                y_title = {"text": text, "box_norm": box_norm}
                continue
            if label == "x_axis_label" and text:
                x_item: dict[str, Any] = {"text": text, "box_norm": box_norm}
                x_value = self._parse_numeric_text(text)
                if x_value is not None:
                    x_item["value"] = x_value
                x_ticks.append(x_item)
                x_labels.append({"text": text, "box_norm": box_norm})
                continue
            if label == "y_axis_label" and text:
                tick_item: dict[str, Any] = {"text": text, "box_norm": box_norm}
                tick_value = self._parse_numeric_text(text)
                if tick_value is not None:
                    tick_item["value"] = tick_value
                y_ticks.append(tick_item)

        x_labels = self._dedupe_text_box_items(x_labels)[:8]
        x_ticks = self._dedupe_text_box_items(x_ticks)[:12]
        y_ticks = self._dedupe_text_box_items(y_ticks)[:12]
        return {
            "chart_title": chart_title,
            "axes": {
                "x": {"title": x_title, "ticks": x_ticks, "labels": x_labels},
                "y": {"title": y_title, "ticks": y_ticks},
            },
        }

    def _empty_axis_context(self) -> dict[str, Any]:
        """Return empty but shape-stable axis context payload."""
        return {
            "chart_title": "",
            "axes": {
                "x": {"title": {}, "ticks": [], "labels": []},
                "y": {"title": {}, "ticks": []},
            },
        }

    def _dedupe_text_box_items(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Dedupe compact items by text + normalized box tuple while preserving order."""
        seen: set[tuple[str, tuple[float, ...]]] = set()
        deduped: list[dict[str, Any]] = []
        for item in items:
            text = str(item.get("text", "")).strip()
            box = item.get("box_norm", [])
            if not isinstance(box, list):
                box = []
            norm_box = tuple(float(v) for v in box if isinstance(v, (int, float)))
            key = (text, norm_box)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped

    def _normalize_text_component_label(self, raw_label: str) -> str:
        """Normalize upstream text-component labels to a fixed canonical set."""
        label = raw_label.strip().lower()
        label = label.replace("(s)", "s")
        cleaned = (
            label.replace("_", " ")
            .replace("-", " ")
            .replace("(", " ")
            .replace(")", " ")
            .replace("'", "")
        )
        cleaned = " ".join(cleaned.split())

        canonical_aliases = {
            "chart title": "chart_title",
            "title or caption associated to the chart": "chart_title",
            "chart title or caption": "chart_title",
            "chart_title": "chart_title",
            "x axis title": "x_axis_title",
            "title associated to the x axis": "x_axis_title",
            "x title": "x_axis_title",
            "x_axis_title": "x_axis_title",
            "x_title": "x_axis_title",
            "y axis title": "y_axis_title",
            "title associated to the y axis": "y_axis_title",
            "y title": "y_axis_title",
            "y_axis_title": "y_axis_title",
            "y_title": "y_axis_title",
            "x axis labels": "x_axis_label",
            "x axis label": "x_axis_label",
            "labels associated to the x axis": "x_axis_label",
            "x label": "x_axis_label",
            "x labels": "x_axis_label",
            "x_axis_label": "x_axis_label",
            "xlabel": "x_axis_label",
            "y axis labels": "y_axis_label",
            "y axis label": "y_axis_label",
            "labels associated to the y axis": "y_axis_label",
            "y label": "y_axis_label",
            "y labels": "y_axis_label",
            "y_axis_label": "y_axis_label",
            "ylabel": "y_axis_label",
            "legend title": "legend_title",
            "title of the legend": "legend_title",
            "legend_title": "legend_title",
            "legend labels": "legend_label",
            "legend label": "legend_label",
            "labels associated to the legend": "legend_label",
            "legend_label": "legend_label",
            "marker labels": "marker_label",
            "marker label": "marker_label",
            "labels associated to markers": "marker_label",
            "marker_label": "marker_label",
            "value labels": "value_label",
            "value label": "value_label",
            "labels associated to values": "value_label",
            "value_label": "value_label",
            "other": "other",
            "miscellaneous other text components": "other",
        }
        if cleaned in canonical_aliases:
            return canonical_aliases[cleaned]
        if label in canonical_aliases:
            return canonical_aliases[label]
        return "other"

    def _extract_ocr_text(self, item: dict[str, Any]) -> str:
        """Extract text from normalized or nested OCR item payloads."""
        text = str(item.get("ocr_text", "")).strip()
        if text:
            return text
        ocr_payload = item.get("ocr")
        if isinstance(ocr_payload, dict):
            nested = str(ocr_payload.get("text", "")).strip()
            if nested:
                return nested
        return ""

    def _extract_norm_box(self, item: dict[str, Any]) -> list[float]:
        """Extract normalized xyxy box if present and valid."""
        box = item.get("box")
        if not isinstance(box, list) or len(box) != 4:
            return []
        if not all(isinstance(value, (int, float)) for value in box):
            return []
        return [float(value) for value in box]

    def _parse_numeric_text(self, text: str) -> float | None:
        """Parse a numeric scalar from OCR text for axis tick summary."""
        cleaned = text.strip().replace("@", "").replace("O", "0").replace("o", "0")
        cleaned = cleaned.replace("l", "1").replace("I", "1").replace(",", "")
        for token in [cleaned, *cleaned.split()]:
            if not token:
                continue
            try:
                return float(token)
            except ValueError:
                continue
        return None

    def _run_and_verify_attempt(
        self,
        request: EvidenceAgentRequest,
        step: EvidencePlanStep,
        attempt_index: int,
        decision: ExecutionStepModelOutput,
        tool_contract: dict[str, Any],
    ) -> ToolExecutionAttempt:
        """Execute one model-produced tool decision and verify result."""
        try:
            effective_decision = self._apply_runtime_injection(
                request=request,
                step=step,
                decision=decision,
                tool_contract=tool_contract,
            )
            tool_outputs = self._run_step_tool(request, step, effective_decision)
            verified = self.tool_output_verifier.run(tool_outputs)
            return self._build_attempt(step, attempt_index, verified, decision)
        except Exception as exc:  # noqa: BLE001
            return ToolExecutionAttempt(
                step_id=step.step_id,
                tool_name=decision.tool_name or step.tool_name,
                purpose=step.purpose,
                attempt_index=attempt_index,
                accepted=False,
                verifier_note="tool_execution_error",
                payload="",
                artifact_paths=[],
                error=str(exc),
                decision_mode=decision.decision_mode,
                decision_why=decision.why,
                decision_tool_name=decision.tool_name or step.tool_name,
                decision_tool_args=dict(decision.tool_args),
                decision_raw_response=decision.raw_response,
            )

    def _apply_runtime_injection(
        self,
        request: EvidenceAgentRequest,
        step: EvidencePlanStep,
        decision: ExecutionStepModelOutput,
        tool_contract: dict[str, Any],
    ) -> ExecutionStepModelOutput:
        """Inject runtime-owned args for tools that should not require model path parameters."""
        if step.tool_name == "axis_tool":
            injected_args = dict(decision.tool_args)
            runtime_defaults = tool_contract.get("axis_runtime_injection", {})
            if not isinstance(runtime_defaults, dict):
                runtime_defaults = {}

            image_path = str(runtime_defaults.get("image_path", "")).strip() or request.gt_image_path
            output_dir = str(runtime_defaults.get("output_dir", "")).strip() or str(
                Path(request.case_dir) / "tool_history"
            )
            ocr_tool_history_path = str(runtime_defaults.get("ocr_tool_history_path", "")).strip()

            if "image_path" not in injected_args or not str(injected_args.get("image_path", "")).strip():
                injected_args["image_path"] = image_path
            if "output_dir" not in injected_args or not str(injected_args.get("output_dir", "")).strip():
                injected_args["output_dir"] = output_dir
            if "ocr_tool_history_path" not in injected_args or not str(
                injected_args.get("ocr_tool_history_path", "")
            ).strip():
                injected_args["ocr_tool_history_path"] = ocr_tool_history_path

            return ExecutionStepModelOutput(
                tool_name=decision.tool_name,
                tool_args=injected_args,
                why=decision.why,
                need_retry=decision.need_retry,
                decision_mode=decision.decision_mode,
                raw_response=decision.raw_response,
            )

        if step.tool_name != "legend_color_mask_tool":
            return decision

        injected_args = dict(decision.tool_args)
        runtime_defaults = tool_contract.get("legend_runtime_injection", {})
        if not isinstance(runtime_defaults, dict):
            runtime_defaults = {}

        image_path = str(runtime_defaults.get("image_path", "")).strip() or request.gt_image_path
        output_dir = str(runtime_defaults.get("output_dir", "")).strip() or str(
            Path(request.case_dir) / "tool_history"
        )
        label = str(runtime_defaults.get("label", "")).strip() or step.step_id
        bbox_xyxy_norm = runtime_defaults.get(
            "bbox_xyxy_norm",
            tool_contract.get("suggested_bbox_xyxy_norm", [0.0, 0.0, 1.0, 1.0]),
        )
        target_colors_rgb = runtime_defaults.get(
            "target_colors_rgb",
            tool_contract.get("legend_target_colors_rgb", []),
        )
        target_color_ranges_rgb = runtime_defaults.get(
            "target_color_ranges_rgb",
            tool_contract.get("legend_target_color_ranges_rgb", []),
        )
        color_tolerance = runtime_defaults.get("color_tolerance", 20.0)
        keep_axis = runtime_defaults.get("keep_axis", True)

        if "image_path" not in injected_args or not str(injected_args.get("image_path", "")).strip():
            injected_args["image_path"] = image_path
        if "output_dir" not in injected_args or not str(injected_args.get("output_dir", "")).strip():
            injected_args["output_dir"] = output_dir
        if "label" not in injected_args or not str(injected_args.get("label", "")).strip():
            injected_args["label"] = label
        if "bbox_xyxy_norm" not in injected_args:
            injected_args["bbox_xyxy_norm"] = bbox_xyxy_norm
        if "target_colors_rgb" not in injected_args:
            injected_args["target_colors_rgb"] = target_colors_rgb
        if "target_color_ranges_rgb" not in injected_args:
            injected_args["target_color_ranges_rgb"] = target_color_ranges_rgb
        if "color_tolerance" not in injected_args:
            injected_args["color_tolerance"] = color_tolerance
        if "keep_axis" not in injected_args:
            injected_args["keep_axis"] = keep_axis

        normalized_colors = self._normalize_selector_colors(injected_args.get("target_colors_rgb"))
        normalized_ranges = self._normalize_selector_ranges(injected_args.get("target_color_ranges_rgb"))
        injected_args["target_colors_rgb"] = normalized_colors
        injected_args["target_color_ranges_rgb"] = normalized_ranges
        self._require_bbox_arg(injected_args, "bbox_xyxy_norm", step.tool_name)
        if not normalized_colors and not normalized_ranges:
            raise ValueError(
                "legend_color_mask_tool requires at least one color selector from getcolor "
                "or known_target_colors_rgb/known_target_color_ranges_rgb."
            )

        return ExecutionStepModelOutput(
            tool_name=decision.tool_name,
            tool_args=injected_args,
            why=decision.why,
            need_retry=decision.need_retry,
            decision_mode=decision.decision_mode,
            raw_response=decision.raw_response,
        )

    def _run_step_tool(
        self,
        request: EvidenceAgentRequest,
        step: EvidencePlanStep,
        decision: ExecutionStepModelOutput,
    ) -> list[ToolOutput]:
        """Run one planned tool step and emit raw tool outputs."""
        tool_name = decision.tool_name or step.tool_name
        if tool_name == "nemotron_bbox_ocr_tool":
            args = decision.tool_args
            return self.tool_runner.run(
                ToolRunRequest(
                    evidence_goal=str(args.get("evidence_goal", request.evidence_goal)),
                    case_dir=str(args.get("case_dir", request.case_dir)),
                    png_stem=str(args.get("png_stem", request.png_stem)),
                    gt_image_path=str(args.get("gt_image_path", request.gt_image_path)),
                    generated_image_path=str(
                        args.get("generated_image_path", request.generated_image_path)
                    ),
                )
            )
        if tool_name == "segment_from_bbox":
            args = decision.tool_args
            image_path = self._require_arg(args, "image_path", tool_name)
            bbox_xyxy_norm = self._require_bbox_arg(args, "bbox_xyxy_norm", tool_name)
            output_dir_value = self._require_arg(args, "output_dir", tool_name)
            label = self._require_arg(args, "label", tool_name)
            output_dir = Path(
                str(output_dir_value)
            )
            result = self.segment_tool.run(
                image_path=str(image_path),
                bbox_xyxy_norm=bbox_xyxy_norm,
                output_dir=str(output_dir),
                label=str(label),
            )
            payload = json.dumps(
                {
                    "summary_json_path": result.summary_json_path,
                    "mask_path": result.mask_path,
                    "overlay_path": result.overlay_path,
                    "mask_area_pixels": result.mask_area_pixels,
                    "grounding_bbox_xyxy_norm": result.input_box_xyxy_norm,
                },
                ensure_ascii=False,
            )
            return [ToolOutput(tool_name=tool_name, payload=payload)]
        if tool_name == "axis_tool":
            args = decision.tool_args
            image_path = self._require_arg(args, "image_path", tool_name)
            axis = self._require_arg(args, "axis", tool_name)
            target_role = self._require_arg(args, "target_role", tool_name)
            probe_values_raw = self._require_arg(args, "probe_values", tool_name)
            output_dir_value = self._require_arg(args, "output_dir", tool_name)
            ocr_tool_history_path = self._require_arg(args, "ocr_tool_history_path", tool_name)
            if not isinstance(probe_values_raw, list):
                raise ValueError("axis_tool requires probe_values as list[float]")
            probe_values = [float(value) for value in probe_values_raw if isinstance(value, (int, float))]
            if not probe_values:
                raise ValueError("axis_tool requires non-empty probe_values from model")
            result = self.axis_tool.run(
                image_path=str(image_path),
                axis=str(axis),
                target_role=str(target_role),
                probe_values=probe_values,
                output_dir=str(output_dir_value),
                ocr_tool_history_path=str(ocr_tool_history_path),
            )
            return [ToolOutput(tool_name=tool_name, payload=json.dumps(result, ensure_ascii=False))]
        if tool_name == "verify_tool":
            args = decision.tool_args
            image_path = self._require_arg(args, "image_path", tool_name)
            target_description = self._require_arg(args, "target_description", tool_name)
            current_box_xyxy_norm = self._require_bbox_arg(args, "current_box_xyxy_norm", tool_name)
            mask_path = self._require_arg(args, "mask_path", tool_name)
            overlay_path = self._require_arg(args, "overlay_path", tool_name)
            context = self._require_arg(args, "context", tool_name)
            if not isinstance(context, dict):
                raise ValueError("verify_tool requires context as object")
            result = self.verify_tool.run(
                image_path=str(image_path),
                target_description=str(target_description),
                current_box_xyxy_norm=current_box_xyxy_norm,
                mask_path=str(mask_path),
                overlay_path=str(overlay_path),
                context=context,
            )
            return [ToolOutput(tool_name=tool_name, payload=json.dumps(result, ensure_ascii=False))]
        if tool_name == "color_tool":
            args = decision.tool_args
            image_path = self._require_arg(args, "image_path", tool_name)
            mask_path = self._require_arg(args, "mask_path", tool_name)
            mode = self._require_arg(args, "mode", tool_name)
            result = self.color_tool.run(
                image_path=str(image_path),
                mask_path=str(mask_path),
                mode=str(mode),
            )
            return [ToolOutput(tool_name=tool_name, payload=json.dumps(result, ensure_ascii=False))]
        if tool_name == "legend_color_mask_tool":
            args = decision.tool_args
            image_path = self._require_arg(args, "image_path", tool_name)
            bbox_xyxy_norm = self._require_bbox_arg(args, "bbox_xyxy_norm", tool_name)
            output_dir = self._require_arg(args, "output_dir", tool_name)
            label = self._require_arg(args, "label", tool_name)
            target_colors_rgb = self._normalize_selector_colors(args.get("target_colors_rgb"))
            target_color_ranges_rgb = self._normalize_selector_ranges(
                args.get("target_color_ranges_rgb")
            )
            if not target_colors_rgb and not target_color_ranges_rgb:
                raise ValueError(
                    "legend_color_mask_tool requires non-empty target_colors_rgb "
                    "or target_color_ranges_rgb."
                )
            color_tolerance = float(args.get("color_tolerance", 20.0))
            keep_axis = bool(args.get("keep_axis", True))
            result = self.legend_color_mask_tool.run_keep_each_color(
                image_path=str(image_path),
                bbox_xyxy_norm=bbox_xyxy_norm,
                output_dir=str(output_dir),
                label=str(label),
                color_tolerance=color_tolerance,
                target_colors_rgb=target_colors_rgb,
                target_color_ranges_rgb=target_color_ranges_rgb,
                keep_axis=keep_axis,
            )
            payload = json.dumps(self._serialize_legend_keep_each_result(result), ensure_ascii=False)
            return [ToolOutput(tool_name=tool_name, payload=payload)]
        raise ValueError(f"Unsupported tool_name in execution step: {tool_name}")

    def _serialize_legend_keep_each_result(self, result: Any) -> dict[str, Any]:
        """Serialize keep-each legend result and keep compatibility fields."""
        outputs_payload: list[dict[str, Any]] = []
        outputs_raw = getattr(result, "outputs", [])
        if isinstance(outputs_raw, list):
            for item in outputs_raw:
                keep_result = getattr(item, "result", None)
                payload_item = {
                    "keep_target_index": int(getattr(item, "keep_target_index", 0)),
                    "keep_target_type": str(getattr(item, "keep_target_type", "")),
                    "keep_color_rgb": getattr(item, "keep_color_rgb", None),
                    "keep_color_range_rgb": getattr(item, "keep_color_range_rgb", None),
                    "masked_target_colors_rgb": getattr(item, "masked_target_colors_rgb", []),
                    "masked_target_color_ranges_rgb": getattr(
                        item, "masked_target_color_ranges_rgb", []
                    ),
                    "mask_path": str(getattr(keep_result, "mask_path", "")),
                    "masked_image_path": str(getattr(keep_result, "masked_image_path", "")),
                    "summary_json_path": str(getattr(keep_result, "summary_json_path", "")),
                    "replaced_pixel_count": int(getattr(keep_result, "replaced_pixel_count", 0)),
                }
                outputs_payload.append(payload_item)

        first_output = outputs_payload[0] if outputs_payload else {}
        return {
            "image_path": str(getattr(result, "image_path", "")),
            "bbox_xyxy_norm": list(getattr(result, "bbox_xyxy_norm", [])),
            "bbox_xyxy_pixel": list(getattr(result, "bbox_xyxy_pixel", [])),
            "summary_json_path": str(getattr(result, "summary_json_path", "")),
            "output_count": len(outputs_payload),
            "outputs": outputs_payload,
            # Compatibility fields for existing downstream consumers/verifier.
            "mask_path": str(first_output.get("mask_path", "")),
            "masked_image_path": str(first_output.get("masked_image_path", "")),
            "replaced_pixel_count": int(first_output.get("replaced_pixel_count", 0)),
        }

    def _require_arg(self, args: dict[str, Any], key: str, tool_name: str) -> Any:
        """Require one tool argument to be present and non-empty."""
        if key not in args:
            raise ValueError(f"{tool_name} missing required model arg: {key}")
        value = args[key]
        if value is None:
            raise ValueError(f"{tool_name} received null model arg: {key}")
        if isinstance(value, str) and not value.strip():
            raise ValueError(f"{tool_name} received empty model arg: {key}")
        return value

    def _require_bbox_arg(self, args: dict[str, Any], key: str, tool_name: str) -> list[float]:
        """Require normalized bbox arg in xyxy format."""
        value = self._require_arg(args, key, tool_name)
        if not isinstance(value, list) or len(value) != 4:
            raise ValueError(f"{tool_name} requires {key} as list[float] with length 4")
        if not all(isinstance(item, (int, float)) for item in value):
            raise ValueError(f"{tool_name} requires numeric {key}")
        return [float(item) for item in value]

    def _build_attempt(
        self,
        step: EvidencePlanStep,
        attempt_index: int,
        verified: list[VerifiedToolOutput],
        decision: ExecutionStepModelOutput,
    ) -> ToolExecutionAttempt:
        """Convert verified outputs into one step-attempt record."""
        if not verified:
            return ToolExecutionAttempt(
                step_id=step.step_id,
                tool_name=step.tool_name,
                purpose=step.purpose,
                attempt_index=attempt_index,
                accepted=False,
                verifier_note="verification_failed_no_output",
                payload="",
                artifact_paths=[],
                decision_mode=decision.decision_mode,
                decision_why=decision.why,
                decision_tool_name=decision.tool_name or step.tool_name,
                decision_tool_args=dict(decision.tool_args),
                decision_raw_response=decision.raw_response,
            )
        primary = verified[0]
        artifact_paths = self._extract_paths(primary.payload)
        return ToolExecutionAttempt(
            step_id=step.step_id,
            tool_name=step.tool_name,
            purpose=step.purpose,
            attempt_index=attempt_index,
            accepted=True,
            verifier_note=primary.verifier_note,
            payload=primary.payload,
            artifact_paths=artifact_paths,
            decision_mode=decision.decision_mode,
            decision_why=decision.why,
            decision_tool_name=decision.tool_name or step.tool_name,
            decision_tool_args=dict(decision.tool_args),
            decision_raw_response=decision.raw_response,
        )

    def _extract_paths(self, payload: str) -> list[str]:
        """Extract path-like fields from JSON payloads."""
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError:
            return []
        if not isinstance(parsed, dict):
            return []
        keys = ("_path", "_dir")
        paths = []
        for key, value in parsed.items():
            if isinstance(value, str) and key.endswith(keys):
                paths.append(value)
        return paths


class EvidenceFormatter:
    """Format accepted attempts into standard evidence records."""

    def __init__(self) -> None:
        """Initialize formatter logger."""
        self.logger = get_logger(__name__)

    def run(self, evidence_goal: str, attempts: list[ToolExecutionAttempt]) -> list[EvidenceRecord]:
        """Build final evidence records from accepted attempts."""
        records: list[EvidenceRecord] = []
        for attempt in attempts:
            if not attempt.accepted:
                continue
            records.append(
                EvidenceRecord(
                    summary=f"[{attempt.tool_name}] {attempt.purpose}",
                    source=f"{attempt.step_id}:{attempt.verifier_note}",
                    artifact_paths=list(attempt.artifact_paths),
                    measurement_metadata={
                        "evidence_goal": evidence_goal,
                        "attempt_index": attempt.attempt_index,
                    },
                    verification_status="accepted",
                )
            )
        if not records:
            records.append(
                EvidenceRecord(
                    summary=f"[goal-only] {evidence_goal}",
                    source="evidence_formatter:fallback_no_accepted_attempt",
                    verification_status="fallback",
                )
            )
        log_kv(self.logger, "evidence_formatter_completed", record_count=len(records))
        return records


class EvidenceAgent:
    """Evidence agent that runs planner, execution loop, formatter, and memory."""

    def __init__(
        self,
        planner: EvidencePlanner | None = None,
        execution_loop: EvidenceToolExecutionLoop | None = None,
        formatter: EvidenceFormatter | None = None,
        tool_registry: ToolRegistry | None = None,
    ) -> None:
        """Initialize evidence agent components."""
        self.logger = get_logger(__name__)
        self.tool_registry = tool_registry or build_default_tool_registry()
        self.planner = planner or EvidencePlanner(tool_registry=self.tool_registry)
        self.execution_loop = execution_loop
        self.formatter = formatter or EvidenceFormatter()

    def configure_execution_runtime(
        self,
        tool_runner: ToolRunner,
        tool_output_verifier: ToolOutputVerifier,
        segment_tool: SegmentFromBboxTool | None = None,
    ) -> None:
        """Bind runtime dependencies for tool execution."""
        self.execution_loop = EvidenceToolExecutionLoop(
            tool_runner=tool_runner,
            tool_output_verifier=tool_output_verifier,
            segment_tool=segment_tool or SegmentFromBboxTool(),
            tool_registry=self.tool_registry,
        )

    def run(self, request: EvidenceAgentRequest) -> EvidenceAgentResult:
        """Run evidence-agent internal workflow end-to-end."""
        if not request.image_context.gt_image_path and request.gt_image_path:
            request.image_context.gt_image_path = request.gt_image_path
        if not request.image_context.generated_image_path and request.generated_image_path:
            request.image_context.generated_image_path = request.generated_image_path
        planner_input = self._build_planner_input(request)
        plan = self.planner.run(planner_input)
        memory = EvidenceMemory()

        for verified in request.verified_tool_outputs:
            payload = verified.payload.strip()
            if not payload:
                continue
            memory.record_attempt(
                ToolExecutionAttempt(
                    step_id="seed_verified_output",
                    tool_name=verified.tool_name,
                    purpose="seed from upstream verified output",
                    attempt_index=1,
                    accepted=True,
                    verifier_note=verified.verifier_note,
                    payload=payload,
                )
            )

        if self.execution_loop is None:
            self.configure_execution_runtime(
                tool_runner=ToolRunner(),
                tool_output_verifier=ToolOutputVerifier(),
            )
        step_attempts = self.execution_loop.run(request, plan, memory)
        records = self.formatter.run(request.evidence_goal, memory.read_accepted_attempts())
        execution_stats = self._build_execution_stats(plan, step_attempts)
        evidence_items = [
            EvidenceItem(summary=record.summary, source=record.source)
            for record in records
        ]
        result = EvidenceAgentResult(
            evidence_goal=request.evidence_goal,
            evidence_items=evidence_items,
            evidence_plan=plan,
            evidence_records=records,
            step_attempts=step_attempts,
            execution_stats=execution_stats,
            evidence_artifact_path="",
        )
        artifact_path = Path(request.case_dir) / f"evidence_{request.png_stem}.json"
        self._save_evidence_artifact(artifact_path, request, result, memory)
        result.evidence_artifact_path = str(artifact_path)
        log_kv(
            self.logger,
            "evidence_agent_completed",
            plan_steps=len(plan.steps),
            attempt_count=len(step_attempts),
            evidence_count=len(evidence_items),
            evidence_artifact_path=result.evidence_artifact_path,
        )
        return result

    def _build_planner_input(self, request: EvidenceAgentRequest) -> EvidencePlannerInput:
        """Build a planner-specific input object without an image_mode field."""
        tool_specs = []
        for name in request.available_tools or self.tool_registry.list_names():
            spec = self.tool_registry.get(name)
            if spec is None:
                continue
            tool_specs.append(
                {
                    "name": spec.name,
                    "description": spec.description,
                    "requires_grounding": spec.requires_grounding,
                    "input_contract": spec.input_contract,
                    "output_contract": spec.output_contract,
                }
            )
        return EvidencePlannerInput(
            route=request.triage_route,
            evidence_goals=list(request.triage_evidence_goals),
            available_tools=list(request.available_tools),
            tool_registry_specs=tool_specs,
            constraints=request.planning_constraints,
            image_context=request.image_context,
        )

    def _save_evidence_artifact(
        self,
        artifact_path: Path,
        request: EvidenceAgentRequest,
        result: EvidenceAgentResult,
        memory: EvidenceMemory,
    ) -> None:
        """Persist a structured evidence artifact for one run."""
        payload = {
            "evidence_goal": request.evidence_goal,
            "triage_route": request.triage_route,
            "triage_reason": request.triage_reason,
            "issue_summary": request.issue_summary,
            "triage_artifact_path": request.triage_artifact_path,
            "gt_image_path": request.gt_image_path,
            "generated_image_path": request.generated_image_path,
            "known_target_colors_rgb": request.known_target_colors_rgb,
            "known_target_color_ranges_rgb": request.known_target_color_ranges_rgb,
            "round_index": request.round_index,
            "max_rounds": request.max_rounds,
            "image_context": {
                "gt_image_path": request.image_context.gt_image_path,
                "generated_image_path": request.image_context.generated_image_path,
                "comparison_image_path": request.image_context.comparison_image_path,
            },
            "planning_constraints": {
                "max_steps": request.planning_constraints.max_steps,
                "max_attempts_per_step": request.planning_constraints.max_attempts_per_step,
                "allow_segmentation": request.planning_constraints.allow_segmentation,
            },
            "plan": {
                "planner_note": result.evidence_plan.planner_note if result.evidence_plan else "",
                "resolved_image_mode": (
                    result.evidence_plan.resolved_image_mode if result.evidence_plan else "unknown"
                ),
                "steps": [
                    {
                        "step_id": step.step_id,
                        "tool_name": step.tool_name,
                        "purpose": step.purpose,
                        "target_ref": step.target_ref,
                        "requires_grounding": step.requires_grounding,
                    }
                    for step in (result.evidence_plan.steps if result.evidence_plan else [])
                ],
            },
            "step_attempts": [
                {
                    "step_id": attempt.step_id,
                    "tool_name": attempt.tool_name,
                    "purpose": attempt.purpose,
                    "attempt_index": attempt.attempt_index,
                    "accepted": attempt.accepted,
                    "verifier_note": attempt.verifier_note,
                    "payload": attempt.payload,
                    "artifact_paths": attempt.artifact_paths,
                    "error": attempt.error,
                    "decision_mode": attempt.decision_mode,
                    "decision_why": attempt.decision_why,
                    "decision_tool_name": attempt.decision_tool_name,
                    "decision_tool_args": attempt.decision_tool_args,
                    "decision_raw_response": attempt.decision_raw_response,
                }
                for attempt in result.step_attempts
            ],
            "evidence_records": [
                {
                    "summary": record.summary,
                    "source": record.source,
                    "artifact_paths": record.artifact_paths,
                    "measurement_metadata": record.measurement_metadata,
                    "verification_status": record.verification_status,
                }
                for record in result.evidence_records
            ],
            "execution_stats": result.execution_stats,
            "memory": {
                "attempt_count": len(memory.read_attempts()),
                "accepted_attempt_count": len(memory.read_accepted_attempts()),
            },
            "evidence_items": [
                {"summary": item.summary, "source": item.source}
                for item in result.evidence_items
            ],
        }
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _build_execution_stats(
        self,
        plan: EvidencePlan,
        attempts: list[ToolExecutionAttempt],
    ) -> dict[str, Any]:
        """Compute step-level success/retry/failure aggregates for this run."""
        if not plan.steps:
            return {
                "step_success_rate": 0.0,
                "retry_rate": 0.0,
                "total_steps": 0,
                "total_attempts": len(attempts),
                "common_failure_reasons": [],
            }

        attempts_by_step: dict[str, list[ToolExecutionAttempt]] = {}
        for attempt in attempts:
            attempts_by_step.setdefault(attempt.step_id, []).append(attempt)

        successful_steps = 0
        retried_steps = 0
        failure_reason_counts: dict[str, int] = {}
        for step in plan.steps:
            step_attempts = attempts_by_step.get(step.step_id, [])
            if any(item.accepted for item in step_attempts):
                successful_steps += 1
            if len(step_attempts) > 1:
                retried_steps += 1
            for item in step_attempts:
                if item.accepted:
                    continue
                reason = (item.error or item.verifier_note or "unknown_failure").strip()
                failure_reason_counts[reason] = failure_reason_counts.get(reason, 0) + 1

        total_steps = len(plan.steps)
        common_failure_reasons = [
            {"reason": reason, "count": count}
            for reason, count in sorted(
                failure_reason_counts.items(),
                key=lambda pair: pair[1],
                reverse=True,
            )[:3]
        ]
        return {
            "step_success_rate": successful_steps / total_steps,
            "retry_rate": retried_steps / total_steps,
            "total_steps": total_steps,
            "total_attempts": len(attempts),
            "common_failure_reasons": common_failure_reasons,
        }
