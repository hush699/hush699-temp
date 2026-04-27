"""Evidence agent with planner, execution loop, formatter, and memory."""

from __future__ import annotations

import base64
import json
import re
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
from src.execution.recipe_compiler import (
    compile_recipe_steps,
    infer_recipe_name,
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
    RecipePlanItem,
    ToolExecutionAttempt,
    ToolOutput,
    ToolRunRequest,
    VerifiedToolOutput,
)
from src.schemas.model import (
    ImageContentPart,
    ModelMessage,
    ModelRequest,
    TextContentPart,
)
from src.tools.axis_confirm_tool import AxisConfirmTool
from src.tools.axis_tool import AxisTool
from src.tools.color_tool import ColorTool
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
        primary_goal_text = self._select_primary_goal_text(planner_input)
        if planner_input.route != "tool_assisted":
            plan = EvidencePlan(
                evidence_goal=primary_goal_text,
                recipes=[],
                steps=[],
            )
            log_kv(
                self.logger,
                "evidence_planner_completed",
                route=planner_input.route,
                step_count=0,
                recipe_count=0,
                planning_mode="deterministic_fallback",
            )
            return plan

        recipe_name = infer_recipe_name(primary_goal_text)
        recipe_target_ref = "axis" if recipe_name == "axis_range_recipe" else "region"
        recipe_items = [
            RecipePlanItem(
                name=recipe_name,
                target_ref=recipe_target_ref,
                goal=primary_goal_text,
            )
        ]
        plan = self._build_plan_from_recipes(
            planner_input=planner_input,
            recipe_items=recipe_items,
        )
        log_kv(
            self.logger,
            "evidence_planner_completed",
            route=planner_input.route,
            step_count=len(plan.steps),
            recipe_count=len(plan.recipes),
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
            recipe_count=len(plan.recipes),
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

        recipe_items = self._parse_recipe_items(
            payload=payload,
            default_goal=self._select_primary_goal_text(planner_input),
        )
        if not recipe_items:
            raise ValueError("EvidencePlanner response missing recipes")
        return self._build_plan_from_recipes(
            planner_input=planner_input,
            recipe_items=recipe_items,
        )

    def _build_plan_from_recipes(
        self,
        planner_input: EvidencePlannerInput,
        recipe_items: list[RecipePlanItem],
    ) -> EvidencePlan:
        """Compile recipe items into one ordered executable plan."""
        normalized_items: list[RecipePlanItem] = []
        for item in recipe_items:
            name = (item.name or "").strip()
            if not name:
                continue
            normalized_items.append(
                RecipePlanItem(
                    name=name,
                    target_ref=(item.target_ref or "").strip(),
                    goal=(item.goal or "").strip(),
                )
            )
        if not normalized_items:
            raise ValueError("At least one non-empty recipe item is required")
        if not planner_input.constraints.allow_segmentation and any(
            item.name == "color_mismatch_recipe" for item in normalized_items
        ):
            raise ValueError("color_mismatch_recipe requires segmentation but allow_segmentation=false")
        global_max_steps = max(1, planner_input.constraints.max_steps)

        steps: list[EvidencePlanStep] = []
        for recipe_index, recipe_item in enumerate(normalized_items, start=1):
            compiled = compile_recipe_steps(
                recipe_name=recipe_item.name,
                tool_registry=self.tool_registry,
                available_tools=planner_input.available_tools,
                target_ref=recipe_item.target_ref,
                max_steps=None,
            )
            for step_index, step in enumerate(compiled, start=1):
                step.step_id = f"recipe_{recipe_index}_step_{step_index}_{step.tool_name}"
                step.recipe_name = recipe_item.name
                steps.append(step)
        if global_max_steps is not None:
            steps = steps[:global_max_steps]

        return EvidencePlan(
            evidence_goal=normalized_items[0].goal or planner_input.route,
            recipes=normalized_items,
            steps=steps,
        )

    def _parse_recipe_names(self, payload: dict[str, Any]) -> list[str]:
        """Parse recipe names from model payload with single-field compatibility."""
        raw_recipe_names = payload.get("recipe_names", [])
        parsed: list[str] = []
        if isinstance(raw_recipe_names, list):
            for item in raw_recipe_names:
                if not isinstance(item, str):
                    continue
                normalized = item.strip()
                if normalized:
                    parsed.append(normalized)
        if parsed:
            return parsed
        fallback = str(payload.get("recipe_name", "")).strip()
        if fallback:
            return [fallback]
        return []

    def _parse_recipe_items(self, payload: dict[str, Any], default_goal: str) -> list[RecipePlanItem]:
        """Parse recipe items from payload, with compatibility fallbacks."""
        raw_recipes = payload.get("recipes", [])
        parsed_items: list[RecipePlanItem] = []
        if isinstance(raw_recipes, list):
            for item in raw_recipes:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name", "")).strip()
                if not name:
                    continue
                target_ref = str(item.get("target_ref", "")).strip()
                goal = str(item.get("goal", "")).strip() or default_goal
                parsed_items.append(
                    RecipePlanItem(
                        name=name,
                        target_ref=target_ref,
                        goal=goal,
                    )
                )
        if parsed_items:
            return parsed_items

        recipe_names = self._parse_recipe_names(payload)
        shared_target_ref = str(payload.get("target_ref", "")).strip()
        shared_goal = str(payload.get("goal", "")).strip() or default_goal
        return [
            RecipePlanItem(
                name=name,
                target_ref=shared_target_ref,
                goal=shared_goal,
            )
            for name in recipe_names
        ]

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
                probe_values = [10.0, 15.0, 20.0, 55.0]
            tool_args = {
                "image_path": runtime_context.get("gt_image_path", ""),
                "axis": "y",
                "target_role": "range_estimation",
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
                "context": {
                    "purpose": step.purpose,
                    "target_ref": model_input.target_ref or step.target_ref,
                    "summary_json_path": latest_segment.get("summary_json_path", ""),
                    "use_model_judge": True,
                },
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
                "mode": str(contract.get("preferred_color_mode", "distribution_ratio_quantized")),
                "quantize": bool(contract.get("preferred_quantize", True)),
                "quantize_bin_size": int(contract.get("preferred_quantize_bin_size", 16)),
                "top_k": int(contract.get("preferred_color_top_k", 40)),
            }
            return ExecutionStepModelOutput(
                tool_name=step.tool_name,
                tool_args=tool_args,
                why="default_color_arguments_from_latest_segment",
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
        axis_confirm_tool: AxisConfirmTool | None = None,
        verify_tool: VerifyTool | None = None,
        color_tool: ColorTool | None = None,
        step_model: ExecutionStepModel | None = None,
        grounding_adapter: GroundingAdapter | None = None,
        max_attempts_per_step: int = 3,
    ) -> None:
        """Initialize loop dependencies."""
        self.tool_runner = tool_runner
        self.tool_output_verifier = tool_output_verifier
        self.segment_tool = segment_tool
        self.axis_tool = axis_tool or AxisTool()
        self.axis_confirm_tool = axis_confirm_tool or AxisConfirmTool()
        self.verify_tool = verify_tool or VerifyTool()
        self.color_tool = color_tool or ColorTool()
        self.tool_registry = tool_registry
        self.step_model = step_model or ExecutionStepModel(tool_registry=tool_registry)
        self.grounding_adapter = grounding_adapter or GroundingAdapter()
        self.max_attempts_per_step = max_attempts_per_step
        self.logger = get_logger(__name__)
        self.preparation_tools = {"nemotron_bbox_ocr_tool", "axis_confirm_tool"}
        self._active_recipe_items_by_name: dict[str, RecipePlanItem] = {}
        self._active_recipe_items_by_index: list[RecipePlanItem] = []

    def run(
        self,
        request: EvidenceAgentRequest,
        plan: EvidencePlan,
        memory: EvidenceMemory,
        stop_on_step_failure: bool = False,
    ) -> list[ToolExecutionAttempt]:
        """Execute steps in order and record attempts."""
        attempts: list[ToolExecutionAttempt] = []
        self._active_recipe_items_by_index = list(plan.recipes)
        self._active_recipe_items_by_name = {
            item.name: item
            for item in plan.recipes
            if isinstance(item.name, str) and item.name.strip()
        }
        max_attempts = max(1, request.planning_constraints.max_attempts_per_step)
        for step_index, step in enumerate(plan.steps):
            step_succeeded = False
            if self._is_preparation_tool(step.tool_name):
                for attempt_index in range(1, max_attempts + 1):
                    attempt = self._run_preparation_attempt(
                        request=request,
                        step=step,
                        memory=memory,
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
                if step.tool_name == "verify_tool":
                    decision = ExecutionStepModelOutput(
                        tool_name=step.tool_name,
                        tool_args={},
                        why="verify_step_uses_local_runtime_args_and_image_judgement",
                        need_retry=True,
                        decision_mode="local_verify",
                        raw_response="",
                    )
                elif step.tool_name == "color_tool":
                    decision = ExecutionStepModelOutput(
                        tool_name=step.tool_name,
                        tool_args={},
                        why="color_step_uses_local_dual_extraction_and_model_selection",
                        need_retry=False,
                        decision_mode="local_color",
                        raw_response="",
                    )
                else:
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
                    if step.tool_name != "verify_tool":
                        step_succeeded = True
                        break
                    verify_state = self._parse_verify_state(attempt.payload)
                    if verify_state["needs_refinement"]:
                        if attempt_index >= max_attempts:
                            step_history.append(
                                ExecutionStepHistoryItem(
                                    attempt_index=attempt.attempt_index,
                                    tool_name=attempt.tool_name,
                                    accepted=False,
                                    verifier_note=attempt.verifier_note,
                                    error=verify_state["reason"] or "verify_requested_refinement",
                                )
                            )
                            last_error = verify_state["reason"] or "verify_requested_refinement"
                            break
                        segment_step = self._resolve_refinement_segment_step(
                            plan_steps=plan.steps,
                            verify_step_index=step_index,
                            verify_step=step,
                        )
                        segment_attempt_index = (
                            len([item for item in attempts if item.step_id == segment_step.step_id]) + 1
                        )
                        segment_attempt = self._run_refinement_segment_attempt(
                            request=request,
                            memory=memory,
                            segment_step=segment_step,
                            refined_bbox=verify_state["refined_box_xyxy_norm"],
                            attempt_index=segment_attempt_index,
                        )
                        attempts.append(segment_attempt)
                        memory.record_attempt(segment_attempt)
                        step_history.append(
                            ExecutionStepHistoryItem(
                                attempt_index=attempt.attempt_index,
                                tool_name=attempt.tool_name,
                                accepted=False,
                                verifier_note=attempt.verifier_note,
                                error=verify_state["reason"] or "verify_requested_refinement",
                            )
                        )
                        last_error = verify_state["reason"] or "verify_requested_refinement"
                        if not segment_attempt.accepted:
                            if not decision.need_retry:
                                break
                        continue
                    if verify_state["ready_for_next_step"]:
                        step_succeeded = True
                        break
                    step_history.append(
                        ExecutionStepHistoryItem(
                            attempt_index=attempt.attempt_index,
                            tool_name=attempt.tool_name,
                            accepted=False,
                            verifier_note=attempt.verifier_note,
                            error=verify_state["reason"] or "verify_not_ready",
                        )
                    )
                    last_error = verify_state["reason"] or "verify_not_ready"
                    if not decision.need_retry:
                        break
                    continue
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

    def _parse_verify_state(self, payload: str) -> dict[str, Any]:
        """Parse verify payload semantics used for local refine-loop control."""
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError:
            parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
        ready_for_next_step = bool(parsed.get("ready_for_next_step", True))
        needs_refinement = bool(parsed.get("needs_refinement", False))
        refined = parsed.get("refined_box_xyxy_norm", [0.0, 0.0, 1.0, 1.0])
        if not isinstance(refined, list) or len(refined) != 4:
            refined = [0.0, 0.0, 1.0, 1.0]
        refined_box = [float(item) for item in refined]
        reason = str(parsed.get("notes", "")).strip()
        return {
            "ready_for_next_step": ready_for_next_step,
            "needs_refinement": needs_refinement,
            "refined_box_xyxy_norm": refined_box,
            "reason": reason,
        }

    def _resolve_refinement_segment_step(
        self,
        plan_steps: list[EvidencePlanStep],
        verify_step_index: int,
        verify_step: EvidencePlanStep,
    ) -> EvidencePlanStep:
        """Resolve which segment step should be rerun when verify requests refinement."""
        for index in range(verify_step_index - 1, -1, -1):
            candidate = plan_steps[index]
            if candidate.tool_name == "segment_from_bbox":
                return candidate
        for candidate in plan_steps:
            if candidate.tool_name == "segment_from_bbox":
                return candidate
        return EvidencePlanStep(
            step_id=f"{verify_step.step_id}_refine_segment",
            tool_name="segment_from_bbox",
            purpose="segment refined region from verify feedback",
            target_ref=verify_step.target_ref or "region",
            requires_grounding=True,
            recipe_name=verify_step.recipe_name,
        )

    def _run_refinement_segment_attempt(
        self,
        request: EvidenceAgentRequest,
        memory: EvidenceMemory,
        segment_step: EvidencePlanStep,
        refined_bbox: list[float],
        attempt_index: int,
    ) -> ToolExecutionAttempt:
        """Execute one segment rerun using verify-provided refined bbox."""
        grounding = self.grounding_adapter.run(
            GroundingRequest(
                step=segment_step,
                evidence_goal=request.evidence_goal,
                gt_image_path=request.gt_image_path,
                generated_image_path=request.generated_image_path,
                accepted_attempts=memory.read_accepted_attempts(),
            )
        )
        tool_contract = self._build_tool_contract(
            request=request,
            step=segment_step,
            grounding=grounding,
            accepted_attempts=memory.read_accepted_attempts(),
        )
        decision = ExecutionStepModelOutput(
            tool_name="segment_from_bbox",
            tool_args={"bbox_xyxy_norm": [float(value) for value in refined_bbox]},
            why="verify_requested_refinement_bbox",
            need_retry=True,
            decision_mode="verify_refinement",
            raw_response="",
        )
        return self._run_and_verify_attempt(
            request=request,
            step=segment_step,
            attempt_index=attempt_index,
            decision=decision,
            tool_contract=tool_contract,
        )

    def _is_preparation_tool(self, tool_name: str) -> bool:
        """Return whether a tool is a local preparation step that bypasses model decisions."""
        return tool_name in self.preparation_tools

    def _run_preparation_attempt(
        self,
        request: EvidenceAgentRequest,
        step: EvidencePlanStep,
        memory: EvidenceMemory,
        attempt_index: int,
    ) -> ToolExecutionAttempt:
        """Execute one preparation tool attempt without model argument generation."""
        if step.tool_name not in {"nemotron_bbox_ocr_tool", "axis_confirm_tool"}:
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
                recipe_name=step.recipe_name,
            )
        if step.tool_name == "nemotron_bbox_ocr_tool":
            args = {
                "evidence_goal": self._resolve_step_recipe_goal(step, request.evidence_goal),
                "case_dir": request.case_dir,
                "png_stem": request.png_stem,
                "gt_image_path": request.gt_image_path,
                "generated_image_path": request.generated_image_path,
            }
        else:
            latest_axis = self._find_latest_axis_payload(memory.read_accepted_attempts())
            if not latest_axis:
                return ToolExecutionAttempt(
                    step_id=step.step_id,
                    tool_name=step.tool_name,
                    purpose=step.purpose,
                    attempt_index=attempt_index,
                    accepted=False,
                    verifier_note="tool_execution_error",
                    payload="",
                    artifact_paths=[],
                    error="axis_confirm_tool requires a prior accepted axis_tool payload",
                    decision_mode="local_preparation",
                    decision_why="missing_axis_payload_for_confirmation",
                    decision_tool_name=step.tool_name,
                    decision_tool_args={},
                    decision_raw_response="",
                    recipe_name=step.recipe_name,
                )
            resolved_goal = self._resolve_step_recipe_goal(step, request.evidence_goal)
            resolved_target_ref = self._resolve_step_recipe_target_ref(step)
            args = {
                "image_path": str(
                    latest_axis.get("axis_focus_guided_path")
                    or latest_axis.get("axis_focus_path")
                    or request.gt_image_path
                ),
                "target_description": (
                    resolved_goal
                    or step.purpose
                    or resolved_target_ref
                    or "Confirm axis start/end range from guided axis image."
                ),
                "axis_payload": latest_axis,
                "context": {
                    "goal": resolved_goal,
                    "target_ref": resolved_target_ref,
                    "step_purpose": step.purpose,
                    "case_dir": request.case_dir,
                    "png_stem": request.png_stem,
                },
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
        refined_bbox = latest_verify.get("refined_box_xyxy_norm", [])
        if not isinstance(refined_bbox, list) or len(refined_bbox) != 4:
            refined_bbox = []
        suggested_bbox = (
            [float(v) for v in refined_bbox]
            if refined_bbox
            else (grounding.bbox_xyxy_norm or [0.0, 0.0, 1.0, 1.0])
        )
        axis_context = self._build_axis_context(latest_bbox_ocr)
        segment_context = self._build_segment_context(latest_bbox_ocr)
        axis_probe_candidates = self._build_axis_probe_candidates(axis_context)
        resolved_recipe_goal = self._resolve_step_recipe_goal(step, request.evidence_goal)
        resolved_recipe_target_ref = self._resolve_step_recipe_target_ref(step)
        axis_runtime_injection = {
            "image_path": request.gt_image_path,
            "output_dir": str(Path(request.case_dir) / "tool_history"),
            "ocr_tool_history_path": str(latest_bbox_ocr.get("ocr_tool_history_path", "")),
        }
        segment_runtime_injection = {
            "image_path": request.gt_image_path,
            "output_dir": str(Path(request.case_dir) / "tool_history"),
            "label": str(step.target_ref or "region"),
        }
        color_runtime_injection = {
            "image_path": request.gt_image_path,
            "mask_path": str(latest_segment.get("mask_path", "")),
            "top_k": 40,
            "selection_image_path": request.gt_image_path,
        }
        verify_runtime_injection = {
            "image_path": request.gt_image_path,
            "target_description": (
                resolved_recipe_goal
                or step.purpose
                or step.target_ref
                or "region target"
            ),
            "current_box_xyxy_norm": latest_segment.get(
                "grounding_bbox_xyxy_norm",
                suggested_bbox,
            ),
            "mask_path": str(latest_segment.get("mask_path", "")),
            "overlay_path": str(latest_segment.get("overlay_path", "")),
            "context": {
                "purpose": step.purpose,
                "target_ref": resolved_recipe_target_ref or "region",
                "goal": resolved_recipe_goal,
                "check": (
                    step.purpose
                    or "Verify the latest segmented target is usable for downstream extraction."
                ),
                "summary_json_path": str(latest_segment.get("summary_json_path", "")),
                "use_model_judge": True,
                "spatial_reference": {
                    "candidate_bboxes": segment_context.get("candidate_bboxes", []),
                    "layout_hints": segment_context.get("layout_hints", {}),
                },
            },
        }
        return {
            "input_contract": dict(spec.input_contract) if spec else {},
            "output_contract": dict(spec.output_contract) if spec else {},
            "goal_context": {
                "recipe_name": step.recipe_name,
                "goal": resolved_recipe_goal,
                "recipe_target_ref": resolved_recipe_target_ref,
                "step_target_ref": step.target_ref or "",
                "step_purpose": step.purpose or "",
            },
            "suggested_bbox_xyxy_norm": suggested_bbox,
            "axis_probe_candidates": axis_probe_candidates,
            "axis_context": axis_context,
            "axis_reference_image_path": request.gt_image_path,
            "segment_reference_image_path": request.gt_image_path,
            "segment_context": segment_context,
            "axis_runtime_injection": axis_runtime_injection,
            "segment_runtime_injection": segment_runtime_injection,
            "color_runtime_injection": color_runtime_injection,
            "verify_runtime_injection": verify_runtime_injection,
            "preferred_color_mode": "distribution_ratio_quantized",
            "preferred_quantize": True,
            "preferred_quantize_bin_size": 16,
            "preferred_color_top_k": 40,
            "latest_segment_payload": latest_segment,
            "latest_verify_payload": latest_verify,
            "latest_bbox_ocr_payload": latest_bbox_ocr,
            "runtime_context": {
                "evidence_goal": resolved_recipe_goal,
                "case_dir": request.case_dir,
                "png_stem": request.png_stem,
                "gt_image_path": request.gt_image_path,
                "generated_image_path": request.generated_image_path,
                "recipe_target_ref": resolved_recipe_target_ref,
                "recipe_goal": resolved_recipe_goal,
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
        if model_enabled:
            input_contract = model_contract.get("input_contract")
            if isinstance(input_contract, dict):
                model_contract["input_contract"] = self._build_model_input_contract(
                    tool_name=tool_name,
                    input_contract=input_contract,
                )
        if tool_name == "axis_tool" and model_enabled:
            model_contract.pop("runtime_context", None)
            model_contract.pop("latest_bbox_ocr_payload", None)
            model_contract.pop("axis_runtime_injection", None)
            model_contract.pop("axis_context", None)
            model_contract.pop("axis_probe_candidates", None)
        if tool_name == "segment_from_bbox" and model_enabled:
            model_contract.pop("runtime_context", None)
            model_contract.pop("latest_bbox_ocr_payload", None)
            model_contract.pop("segment_runtime_injection", None)
            model_contract.pop("axis_context", None)
            model_contract.pop("axis_probe_candidates", None)
            model_contract.pop("axis_runtime_injection", None)
            model_contract.pop("preferred_color_mode", None)
            model_contract.pop("latest_segment_payload", None)
            model_contract.pop("latest_verify_payload", None)
            model_contract.pop("suggested_bbox_xyxy_norm", None)
        if tool_name == "verify_tool" and model_enabled:
            model_contract.pop("runtime_context", None)
            model_contract.pop("latest_segment_payload", None)
            model_contract.pop("latest_verify_payload", None)
            model_contract.pop("latest_bbox_ocr_payload", None)
            model_contract.pop("verify_runtime_injection", None)
            model_contract.pop("segment_runtime_injection", None)
            model_contract.pop("axis_runtime_injection", None)
            model_contract.pop("axis_context", None)
            model_contract.pop("segment_context", None)
            model_contract.pop("axis_probe_candidates", None)
            model_contract.pop("preferred_color_mode", None)
            model_contract.pop("suggested_bbox_xyxy_norm", None)
            model_contract.pop("color_runtime_injection", None)
        if tool_name == "color_tool" and model_enabled:
            model_contract.pop("runtime_context", None)
            model_contract.pop("latest_segment_payload", None)
            model_contract.pop("latest_verify_payload", None)
            model_contract.pop("latest_bbox_ocr_payload", None)
            model_contract.pop("verify_runtime_injection", None)
            model_contract.pop("segment_runtime_injection", None)
            model_contract.pop("axis_runtime_injection", None)
            model_contract.pop("axis_context", None)
            model_contract.pop("segment_context", None)
            model_contract.pop("axis_probe_candidates", None)
            model_contract.pop("suggested_bbox_xyxy_norm", None)
            model_contract.pop("color_runtime_injection", None)
        return model_contract

    def _build_model_input_contract(
        self,
        tool_name: str,
        input_contract: dict[str, Any],
    ) -> dict[str, Any]:
        """Build model-visible input contract with only semantic fields."""
        semantic_keys_by_tool = {
            "nemotron_bbox_ocr_tool": set(),
            "segment_from_bbox": {"bbox_xyxy_norm", "segment_context", "goal_context"},
            "axis_tool": {"axis", "target_role", "probe_values"},
            "verify_tool": {"context", "goal_context"},
            "color_tool": {"top_k", "quantize_bin_size", "selection_image_path", "goal_context"},
        }
        allowed = semantic_keys_by_tool.get(tool_name)
        if allowed is None:
            return dict(input_contract)
        return {
            key: value
            for key, value in input_contract.items()
            if key in allowed
        }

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

    def _find_latest_axis_payload(
        self,
        accepted_attempts: list[ToolExecutionAttempt],
    ) -> dict[str, Any]:
        """Return latest accepted axis payload if available."""
        for attempt in reversed(accepted_attempts):
            if attempt.tool_name != "axis_tool":
                continue
            try:
                parsed = json.loads(attempt.payload)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
        return {}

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

    def _build_segment_context(self, latest_bbox_ocr: dict[str, Any]) -> dict[str, Any]:
        """Build compressed bbox candidates with OCR text for segment selection."""
        ocr_path = str(latest_bbox_ocr.get("ocr_tool_history_path", "")).strip()
        if not ocr_path:
            return {"candidate_bboxes": [], "layout_hints": {}}
        path = Path(ocr_path)
        if not path.exists():
            return {"candidate_bboxes": [], "layout_hints": {}}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {"candidate_bboxes": [], "layout_hints": {}}
        if not isinstance(payload, dict):
            return {"candidate_bboxes": [], "layout_hints": {}}
        raw_items = payload.get("items", [])
        if not isinstance(raw_items, list):
            return {"candidate_bboxes": [], "layout_hints": {}}

        candidate_bboxes: list[dict[str, Any]] = []
        legend_bboxes: list[dict[str, Any]] = []
        x_label_bboxes: list[dict[str, Any]] = []
        y_label_bboxes: list[dict[str, Any]] = []
        chart_title_bboxes: list[dict[str, Any]] = []
        for raw in raw_items:
            if not isinstance(raw, dict):
                continue
            box_norm = self._extract_norm_box(raw)
            if len(box_norm) != 4:
                continue
            norm_box = [self._clamp_norm(value) for value in box_norm]
            text = self._extract_ocr_text(raw)
            canonical_label = self._normalize_text_component_label(str(raw.get("label", "")))
            compact = {
                "id": raw.get("id", ""),
                "label": str(raw.get("label", "")).strip(),
                "box_norm": norm_box,
                "text": text[:80],
                "orientation": str(raw.get("orientation", "")).strip(),
                "score": float(raw.get("score", 0.0) or 0.0),
            }
            candidate_bboxes.append(compact)
            if canonical_label in {"legend_label", "legend_title"}:
                legend_bboxes.append(compact)
            elif canonical_label == "x_axis_label":
                x_label_bboxes.append(compact)
            elif canonical_label == "y_axis_label":
                y_label_bboxes.append(compact)
            elif canonical_label == "chart_title":
                chart_title_bboxes.append(compact)
        deduped = self._dedupe_bbox_candidates(candidate_bboxes)
        deduped_x_labels = self._dedupe_bbox_candidates(x_label_bboxes)
        deduped_legend = self._dedupe_bbox_candidates(legend_bboxes)
        deduped_y_labels = self._dedupe_bbox_candidates(y_label_bboxes)
        deduped_chart_titles = self._dedupe_bbox_candidates(chart_title_bboxes)

        rightmost_x_label = self._select_rightmost_box(deduped_x_labels)
        plot_area_hint = self._infer_plot_area_hint(
            x_label_bboxes=deduped_x_labels,
            y_label_bboxes=deduped_y_labels,
            chart_title_bboxes=deduped_chart_titles,
        )
        return {
            "candidate_bboxes": deduped[:40],
            "layout_hints": {
                "plot_area_hint": plot_area_hint,
                "rightmost_x_label": rightmost_x_label,
                "legend_bboxes": deduped_legend[:8],
            },
        }

    def _select_rightmost_box(self, boxes: list[dict[str, Any]]) -> dict[str, Any]:
        """Return the rightmost box by x-center for relative-position hints."""
        if not boxes:
            return {}
        ranked = sorted(
            boxes,
            key=lambda item: self._box_center(item.get("box_norm", []))[0],
        )
        return ranked[-1]

    def _infer_plot_area_hint(
        self,
        x_label_bboxes: list[dict[str, Any]],
        y_label_bboxes: list[dict[str, Any]],
        chart_title_bboxes: list[dict[str, Any]],
    ) -> list[float]:
        """Estimate a coarse plot-area normalized bbox from OCR anchors."""
        left = 0.08
        top = 0.08
        right = 0.98
        bottom = 0.92
        if y_label_bboxes:
            left = max(float(item["box_norm"][2]) for item in y_label_bboxes) + 0.01
        if x_label_bboxes:
            bottom = min(float(item["box_norm"][1]) for item in x_label_bboxes) - 0.01
        if chart_title_bboxes:
            top = max(float(item["box_norm"][3]) for item in chart_title_bboxes) + 0.02
        left = self._clamp_norm(left)
        top = self._clamp_norm(top)
        right = self._clamp_norm(max(right, left + 0.05))
        bottom = self._clamp_norm(max(bottom, top + 0.05))
        return [left, top, right, bottom]

    def _box_center(self, box_norm: list[float]) -> tuple[float, float]:
        """Return center point for normalized xyxy box."""
        if not isinstance(box_norm, list) or len(box_norm) != 4:
            return (0.0, 0.0)
        x_center = (float(box_norm[0]) + float(box_norm[2])) / 2.0
        y_center = (float(box_norm[1]) + float(box_norm[3])) / 2.0
        return (x_center, y_center)

    def _empty_axis_context(self) -> dict[str, Any]:
        """Return empty but shape-stable axis context payload."""
        return {
            "chart_title": "",
            "axes": {
                "x": {"title": {}, "ticks": [], "labels": []},
                "y": {"title": {}, "ticks": []},
            },
        }

    def _build_axis_probe_candidates(self, axis_context: dict[str, Any]) -> list[float]:
        """Build probe values that bracket likely axis range start/end."""
        ticks_raw = (
            axis_context.get("axes", {})
            .get("y", {})
            .get("ticks", [])
            if isinstance(axis_context, dict)
            else []
        )
        numeric_values: list[float] = []
        for item in ticks_raw:
            if not isinstance(item, dict):
                continue
            value = item.get("value")
            if isinstance(value, (int, float)):
                numeric_values.append(float(value))
                continue
            text_value = self._parse_numeric_text(str(item.get("text", "")))
            if text_value is not None:
                numeric_values.append(float(text_value))
        numeric_values = sorted({value for value in numeric_values})
        if len(numeric_values) < 2:
            return [10.0, 15.0, 20.0, 55.0]

        step = numeric_values[1] - numeric_values[0]
        if step <= 0:
            step = 10.0
        low = numeric_values[0]
        high = numeric_values[-1]
        lower_mid = low - step / 2.0
        upper_mid = high + step / 2.0
        candidates = [low - step, lower_mid, low, high, upper_mid, high + step]
        return [float(value) for value in candidates]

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

    def _clamp_norm(self, value: float) -> float:
        """Clamp normalized coordinate values to [0, 1]."""
        return max(0.0, min(1.0, float(value)))

    def _dedupe_bbox_candidates(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Dedupe bbox candidates by normalized box and OCR text while preserving order."""
        seen: set[tuple[float, float, float, float, str]] = set()
        deduped: list[dict[str, Any]] = []
        for item in items:
            box = item.get("box_norm", [])
            if not isinstance(box, list) or len(box) != 4:
                continue
            text = str(item.get("text", "")).strip()
            key = (
                float(box[0]),
                float(box[1]),
                float(box[2]),
                float(box[3]),
                text,
            )
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped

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
                attempt_index=attempt_index,
            )
            tool_outputs = self._run_step_tool(request, step, effective_decision)
            verified = self.tool_output_verifier.run(tool_outputs)
            debug_path = self._save_attempt_debug_artifact(
                request=request,
                step=step,
                attempt_index=attempt_index,
                decision=decision,
                effective_decision=effective_decision,
                tool_outputs=tool_outputs,
                verified=verified,
                error="",
            )
            return self._build_attempt(
                step=step,
                attempt_index=attempt_index,
                verified=verified,
                decision=decision,
                effective_decision=effective_decision,
                debug_artifact_path=debug_path,
            )
        except Exception as exc:  # noqa: BLE001
            error_text = str(exc)
            debug_path = self._save_attempt_debug_artifact(
                request=request,
                step=step,
                attempt_index=attempt_index,
                decision=decision,
                effective_decision=decision,
                tool_outputs=[],
                verified=[],
                error=error_text,
            )
            return ToolExecutionAttempt(
                step_id=step.step_id,
                tool_name=decision.tool_name or step.tool_name,
                purpose=step.purpose,
                attempt_index=attempt_index,
                accepted=False,
                verifier_note="tool_execution_error",
                payload="",
                artifact_paths=[debug_path] if debug_path else [],
                error=error_text,
                decision_mode=decision.decision_mode,
                decision_why=decision.why,
                decision_tool_name=decision.tool_name or step.tool_name,
                decision_tool_args=dict(decision.tool_args),
                decision_raw_response=decision.raw_response,
                recipe_name=step.recipe_name,
            )

    def _apply_runtime_injection(
        self,
        request: EvidenceAgentRequest,
        step: EvidencePlanStep,
        decision: ExecutionStepModelOutput,
        tool_contract: dict[str, Any],
        attempt_index: int = 1,
    ) -> ExecutionStepModelOutput:
        """Inject runtime-owned args for tools that should not require model path parameters."""
        if step.tool_name not in {"axis_tool", "segment_from_bbox", "verify_tool", "color_tool"}:
            return decision
        injected_args = dict(decision.tool_args)
        if step.tool_name == "axis_tool":
            runtime_defaults = tool_contract.get("axis_runtime_injection", {})
        elif step.tool_name == "segment_from_bbox":
            runtime_defaults = tool_contract.get("segment_runtime_injection", {})
        elif step.tool_name == "color_tool":
            runtime_defaults = tool_contract.get("color_runtime_injection", {})
        else:
            runtime_defaults = tool_contract.get("verify_runtime_injection", {})
        if not isinstance(runtime_defaults, dict):
            runtime_defaults = {}

        image_path = str(runtime_defaults.get("image_path", "")).strip() or request.gt_image_path
        output_dir = str(runtime_defaults.get("output_dir", "")).strip() or str(
            Path(request.case_dir) / "tool_history"
        )
        label = str(runtime_defaults.get("label", "")).strip() or str(step.target_ref or "region")
        ocr_tool_history_path = str(runtime_defaults.get("ocr_tool_history_path", "")).strip()

        if "image_path" not in injected_args or not str(injected_args.get("image_path", "")).strip():
            injected_args["image_path"] = image_path
        if "output_dir" not in injected_args or not str(injected_args.get("output_dir", "")).strip():
            injected_args["output_dir"] = output_dir
        if step.tool_name == "segment_from_bbox":
            attempt_dir = Path(output_dir) / step.step_id / f"attempt_{attempt_index}"
            safe_label = f"{label}_a{attempt_index}"
            injected_args["output_dir"] = str(attempt_dir)
            injected_args["label"] = safe_label
        if step.tool_name == "axis_tool":
            if "ocr_tool_history_path" not in injected_args or not str(
                injected_args.get("ocr_tool_history_path", "")
            ).strip():
                injected_args["ocr_tool_history_path"] = ocr_tool_history_path
        if step.tool_name == "verify_tool":
            target_description = str(runtime_defaults.get("target_description", "")).strip() or (
                step.purpose or step.target_ref or "region target"
            )
            current_box = runtime_defaults.get("current_box_xyxy_norm", [0.0, 0.0, 1.0, 1.0])
            if not isinstance(current_box, list) or len(current_box) != 4:
                current_box = [0.0, 0.0, 1.0, 1.0]
            current_box = [float(v) for v in current_box]
            mask_path = str(runtime_defaults.get("mask_path", "")).strip()
            overlay_path = str(runtime_defaults.get("overlay_path", "")).strip()
            context_defaults = runtime_defaults.get("context", {})
            if not isinstance(context_defaults, dict):
                context_defaults = {}
            # Verify runtime-owned fields must always come from local artifacts, not model-provided paths.
            injected_args["image_path"] = image_path
            injected_args["target_description"] = target_description
            injected_args["current_box_xyxy_norm"] = current_box
            injected_args["mask_path"] = mask_path
            injected_args["overlay_path"] = overlay_path
            raw_context = injected_args.get("context")
            if not isinstance(raw_context, dict):
                raw_context = {}
            injected_args["context"] = {**context_defaults, **raw_context}
        if step.tool_name == "color_tool":
            mask_path = str(runtime_defaults.get("mask_path", "")).strip()
            selection_image_path = str(runtime_defaults.get("selection_image_path", "")).strip()
            injected_args["image_path"] = image_path
            if mask_path:
                injected_args["mask_path"] = mask_path
            if selection_image_path:
                injected_args["selection_image_path"] = selection_image_path
            mode = str(injected_args.get("mode", "")).strip()
            if not mode:
                injected_args["mode"] = "distribution_ratio_quantized"
            if "quantize" not in injected_args:
                injected_args["quantize"] = True
            if "quantize_bin_size" not in injected_args:
                injected_args["quantize_bin_size"] = 16
            if "top_k" not in injected_args:
                injected_args["top_k"] = int(runtime_defaults.get("top_k", 40) or 40)

        return ExecutionStepModelOutput(
            tool_name=decision.tool_name,
            tool_args=injected_args,
            why=decision.why,
            need_retry=decision.need_retry,
            decision_mode=decision.decision_mode,
            raw_response=decision.raw_response,
        )

    def _save_attempt_debug_artifact(
        self,
        request: EvidenceAgentRequest,
        step: EvidencePlanStep,
        attempt_index: int,
        decision: ExecutionStepModelOutput,
        effective_decision: ExecutionStepModelOutput,
        tool_outputs: list[ToolOutput],
        verified: list[VerifiedToolOutput],
        error: str,
    ) -> str:
        """Persist per-attempt debug trace with raw/effective args and outputs."""
        debug_dir = Path(request.case_dir) / "tool_history" / "attempt_debug"
        debug_dir.mkdir(parents=True, exist_ok=True)
        debug_path = debug_dir / f"{step.step_id}_attempt_{attempt_index}.json"
        payload = {
            "step_id": step.step_id,
            "tool_name": step.tool_name,
            "attempt_index": attempt_index,
            "decision_mode": decision.decision_mode,
            "decision_why": decision.why,
            "raw_model_response": decision.raw_response,
            "raw_model_tool_args": dict(decision.tool_args),
            "effective_tool_args": dict(effective_decision.tool_args),
            "tool_outputs": [
                {
                    "tool_name": item.tool_name,
                    "payload": item.payload,
                }
                for item in tool_outputs
            ],
            "verified_outputs": [
                {
                    "tool_name": item.tool_name,
                    "payload": item.payload,
                    "verifier_note": item.verifier_note,
                }
                for item in verified
            ],
            "error": error,
        }
        debug_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(debug_path)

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
        if tool_name == "axis_confirm_tool":
            args = decision.tool_args
            image_path = self._require_arg(args, "image_path", tool_name)
            target_description = self._require_arg(args, "target_description", tool_name)
            axis_payload = self._require_arg(args, "axis_payload", tool_name)
            if not isinstance(axis_payload, dict):
                raise ValueError("axis_confirm_tool requires axis_payload as object")
            context = args.get("context", {})
            if not isinstance(context, dict):
                context = {}
            result = self.axis_confirm_tool.run(
                image_path=str(image_path),
                target_description=str(target_description),
                axis_payload=axis_payload,
                context=context,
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
            quantize_bin_size = int(args.get("quantize_bin_size", 16))
            top_k = int(args.get("top_k", 40))
            selection_image_path = str(args.get("selection_image_path", "")).strip() or str(image_path)
            result = self.color_tool.run_dual(
                image_path=str(image_path),
                mask_path=str(mask_path),
                quantize_bin_size=quantize_bin_size,
                top_k=top_k,
            )
            selection = self._select_color_hex_for_evidence(
                step=step,
                color_result=result,
                selection_image_path=selection_image_path,
            )
            result["selected_hex"] = selection["selected_hex"]
            result["selection_source"] = selection["selection_source"]
            result["selection_why"] = selection["selection_why"]
            return [ToolOutput(tool_name=tool_name, payload=json.dumps(result, ensure_ascii=False))]
        raise ValueError(f"Unsupported tool_name in execution step: {tool_name}")

    def _select_color_hex_for_evidence(
        self,
        step: EvidencePlanStep,
        color_result: dict[str, Any],
        selection_image_path: str = "",
    ) -> dict[str, str]:
        """Select one final HEX color from distribution candidates using model-first policy."""
        candidates_raw = color_result.get("color_candidates", [])
        if not isinstance(candidates_raw, list) or not candidates_raw:
            candidates_raw = color_result.get("color_distribution_hex", [])
        if not isinstance(candidates_raw, list):
            candidates_raw = []
        candidates: list[dict[str, Any]] = []
        for item in candidates_raw:
            if not isinstance(item, dict):
                continue
            hex_value = self._normalize_hex(str(item.get("hex", "")))
            ratio = item.get("score", item.get("ratio", 0.0))
            if not hex_value:
                continue
            try:
                ratio_value = float(ratio)
            except (TypeError, ValueError):
                ratio_value = 0.0
            try:
                ratio_raw_value = float(item.get("ratio_raw", ratio_value))
            except (TypeError, ValueError):
                ratio_raw_value = ratio_value
            try:
                ratio_quantized_value = float(item.get("ratio_quantized", ratio_value))
            except (TypeError, ValueError):
                ratio_quantized_value = ratio_value
            candidates.append(
                {
                    "hex": hex_value,
                    "ratio": ratio_value,
                    "ratio_raw": ratio_raw_value,
                    "ratio_quantized": ratio_quantized_value,
                    "support_methods": list(item.get("support_methods", []))
                    if isinstance(item.get("support_methods", []), list)
                    else [],
                }
            )
        if not candidates:
            return {
                "selected_hex": "",
                "selection_source": "no_candidates",
                "selection_why": "color_candidates_empty",
            }

        recipe_goal = self._resolve_step_recipe_goal(step, "")
        recipe_target_ref = self._resolve_step_recipe_target_ref(step)
        fallback_hex = self._choose_color_fallback_hex(candidates)

        if not self.step_model.model_enabled or self.step_model.model_client is None:
            return {
                "selected_hex": fallback_hex,
                "selection_source": "fallback_target_aware",
                "selection_why": "execution_model_disabled_for_color_selection",
            }

        enriched_candidates = []
        for item in candidates:
            hex_value = str(item.get("hex", "")).strip().upper()
            ratio_value = float(item.get("ratio", 0.0))
            enriched_candidates.append(
                {
                    "hex": hex_value,
                    "score": ratio_value,
                }
            )
        user_payload = {
            "target_intent": {
                "recipe_name": step.recipe_name,
                "recipe_goal": recipe_goal,
                "recipe_target_ref": recipe_target_ref,
                "step_target_ref": step.target_ref,
                "step_purpose": step.purpose,
            },
            "target_description": recipe_goal or step.purpose or step.target_ref or "target region color",
            "candidate_colors": enriched_candidates,
        }
        messages = self._build_color_selector_messages(
            user_payload=user_payload,
            selection_image_path=selection_image_path,
        )
        try:
            response = self.step_model.model_client.generate(
                ModelRequest(
                    model_name=self.step_model.model_name,
                    messages=messages,
                    temperature=self.step_model.temperature,
                )
            )
            parsed = self._parse_json_object_text(response.content)
            if not isinstance(parsed, dict):
                raise ValueError("color_selection_response_not_object")
            selected_hex = self._normalize_hex(str(parsed.get("selected_hex", "")))
            why = str(parsed.get("why", "")).strip() or "model_selected_from_candidates"
            candidate_hexes = {item["hex"] for item in candidates}
            if selected_hex and selected_hex in candidate_hexes:
                return {
                    "selected_hex": selected_hex,
                    "selection_source": "model",
                    "selection_why": why,
                }
            return {
                "selected_hex": fallback_hex,
                "selection_source": "fallback_target_aware",
                "selection_why": "model_selected_hex_not_in_candidates",
            }
        except Exception as exc:  # noqa: BLE001
            log_kv(self.logger, "color_selection_model_failed", reason=str(exc))
            return {
                "selected_hex": fallback_hex,
                "selection_source": "fallback_target_aware",
                "selection_why": "model_selection_failed",
            }

    def _parse_json_object_text(self, text: str) -> dict[str, Any]:
        """Parse JSON object text with a tolerant fallback for wrapped responses."""
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        # Fallback: extract the first {...} block when provider wraps output.
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            raise ValueError("no_json_object_found_in_response")
        parsed = json.loads(match.group(0))
        if not isinstance(parsed, dict):
            raise ValueError("parsed_json_not_object")
        return parsed

    def _build_color_selector_messages(
        self,
        user_payload: dict[str, Any],
        selection_image_path: str,
    ) -> list[ModelMessage]:
        """Build color-selection model messages with optional segmentation image."""
        system_prompt = (
            "You are a color selector. "
            "Return EXACTLY one JSON object and nothing else. "
            "Output schema must be: {\"selected_hex\":\"#RRGGBB\",\"why\":\"...\"}. "
            "Do not output markdown, code fences, or extra keys. "
            "selected_hex must be one of candidate_colors[].hex. "
            "Select the candidate color that is semantically closest to the intended target object/position. "
            "Use target_intent + target_description as primary intent. "
            "Select target-object color using the goal and target reference."
        )
        user_text = (
            "Pick the most likely TARGET OBJECT color from candidates only.\n"
            "Use target_intent.recipe_goal and target_intent.recipe_target_ref to disambiguate what object is intended.\n"
            "If recipe_goal specifies direction/position (for example rightmost marker), prefer colors consistent with that target intent.\n"
            "candidate_colors[].score is the pixel ratio (0-1) within the masked region, not model confidence.\n"
            f"{json.dumps(user_payload, ensure_ascii=False, indent=2)}"
        )
        if selection_image_path:
            image_path = Path(selection_image_path)
            if image_path.exists() and image_path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                return [
                    ModelMessage(role="system", content=system_prompt),
                    ModelMessage(
                        role="user",
                        content=[
                            TextContentPart(text=user_text),
                            ImageContentPart(image_url=self._image_to_data_url(image_path)),
                        ],
                    ),
                ]
        return [
            ModelMessage(role="system", content=system_prompt),
            ModelMessage(role="user", content=user_text),
        ]

    def _image_to_data_url(self, path: Path) -> str:
        """Encode one local image as base64 data URL for multimodal model input."""
        suffix = path.suffix.lower()
        if suffix in {".jpg", ".jpeg"}:
            mime = "image/jpeg"
        elif suffix == ".webp":
            mime = "image/webp"
        else:
            mime = "image/png"
        payload = base64.b64encode(path.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{payload}"

    def _resolve_step_recipe_item(self, step: EvidencePlanStep) -> RecipePlanItem | None:
        """Resolve recipe metadata for one step using active plan recipe map."""
        recipe_index = self._parse_step_recipe_index(step.step_id)
        if (
            recipe_index is not None
            and 1 <= recipe_index <= len(self._active_recipe_items_by_index)
        ):
            return self._active_recipe_items_by_index[recipe_index - 1]
        recipe_name = str(step.recipe_name or "").strip()
        if not recipe_name:
            return None
        return self._active_recipe_items_by_name.get(recipe_name)

    @staticmethod
    def _parse_step_recipe_index(step_id: str) -> int | None:
        """Extract the 1-based recipe index from step ids like `recipe_2_step_1_tool`."""
        parts = str(step_id or "").split("_")
        if len(parts) < 2 or parts[0] != "recipe":
            return None
        try:
            return int(parts[1])
        except ValueError:
            return None

    def _resolve_step_recipe_goal(self, step: EvidencePlanStep, default_goal: str) -> str:
        """Resolve per-step recipe goal with fallback to provided default goal."""
        recipe_item = self._resolve_step_recipe_item(step)
        if recipe_item is not None:
            resolved = str(recipe_item.goal or "").strip()
            if resolved:
                return resolved
        return str(default_goal or "").strip()

    def _resolve_step_recipe_target_ref(self, step: EvidencePlanStep) -> str:
        """Resolve per-step recipe target_ref with fallback to step target_ref."""
        recipe_item = self._resolve_step_recipe_item(step)
        if recipe_item is not None:
            resolved = str(recipe_item.target_ref or "").strip()
            if resolved:
                return resolved
        return str(step.target_ref or "").strip()

    def _choose_color_fallback_hex(self, candidates: list[dict[str, float | str]]) -> str:
        """Choose local fallback color by descending candidate score."""
        sorted_by_ratio = sorted(candidates, key=lambda item: float(item.get("ratio", 0.0)), reverse=True)
        if not sorted_by_ratio:
            return ""
        return str(sorted_by_ratio[0]["hex"])

    def _normalize_hex(self, value: str) -> str:
        """Normalize hex string to '#RRGGBB' when valid."""
        token = value.strip().upper()
        if not token:
            return ""
        if not token.startswith("#"):
            token = f"#{token}"
        if not re.fullmatch(r"#[0-9A-F]{6}", token):
            return ""
        return token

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
        effective_decision: ExecutionStepModelOutput,
        debug_artifact_path: str = "",
    ) -> ToolExecutionAttempt:
        """Convert verified outputs into one step-attempt record."""
        if not verified:
            artifact_paths = []
            if debug_artifact_path:
                artifact_paths.append(debug_artifact_path)
            return ToolExecutionAttempt(
                step_id=step.step_id,
                tool_name=step.tool_name,
                purpose=step.purpose,
                attempt_index=attempt_index,
                accepted=False,
                verifier_note="verification_failed_no_output",
                payload="",
                artifact_paths=artifact_paths,
                decision_mode=decision.decision_mode,
                decision_why=decision.why,
                decision_tool_name=decision.tool_name or step.tool_name,
                decision_tool_args=dict(decision.tool_args),
                decision_raw_response=decision.raw_response,
                recipe_name=step.recipe_name,
            )
        primary = verified[0]
        artifact_paths = self._extract_paths(primary.payload)
        if debug_artifact_path:
            artifact_paths.append(debug_artifact_path)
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
            recipe_name=step.recipe_name,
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
                    recipe_name=attempt.recipe_name,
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
                    recipe_name="seed_verified_output",
                )
            )

        if self.execution_loop is None:
            self.configure_execution_runtime(
                tool_runner=ToolRunner(),
                tool_output_verifier=ToolOutputVerifier(),
            )
        step_attempts = self.execution_loop.run(request, plan, memory)
        records = self.formatter.run(request.evidence_goal, memory.read_accepted_attempts())
        recipe_results = self._build_recipe_results(plan, records, step_attempts)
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
            recipe_results=recipe_results,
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
                "recipes": [
                    {
                        "name": recipe.name,
                        "target_ref": recipe.target_ref,
                        "goal": recipe.goal,
                    }
                    for recipe in (result.evidence_plan.recipes if result.evidence_plan else [])
                ],
                "steps": [
                    {
                        "step_id": step.step_id,
                        "tool_name": step.tool_name,
                        "purpose": step.purpose,
                        "target_ref": step.target_ref,
                        "requires_grounding": step.requires_grounding,
                        "recipe_name": step.recipe_name,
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
                    "recipe_name": attempt.recipe_name,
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
                    "recipe_name": record.recipe_name,
                }
                for record in result.evidence_records
            ],
            "recipe_results": result.recipe_results,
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

    def _build_recipe_results(
        self,
        plan: EvidencePlan,
        records: list[EvidenceRecord],
        attempts: list[ToolExecutionAttempt],
    ) -> list[dict[str, Any]]:
        """Build result-oriented per-recipe summaries from detailed attempts and records."""
        summaries: list[dict[str, Any]] = []
        if not plan.recipes:
            return summaries

        accepted_attempts: list[dict[str, Any]] = []
        for attempt in attempts:
            if not attempt.accepted:
                continue
            payload_value: Any
            try:
                payload_value = json.loads(attempt.payload)
            except json.JSONDecodeError:
                payload_value = attempt.payload
            accepted_attempts.append(
                {
                    "step_id": attempt.step_id,
                    "tool_name": attempt.tool_name,
                    "verifier_note": attempt.verifier_note,
                    "payload": payload_value,
                    "recipe_name": attempt.recipe_name,
                }
            )

        for recipe in plan.recipes:
            recipe_attempts = [
                item for item in accepted_attempts if item["recipe_name"] == recipe.name
            ]
            recipe_records = [
                {
                    "summary": record.summary,
                    "source": record.source,
                    "measurement_metadata": record.measurement_metadata,
                }
                for record in records
                if record.recipe_name == recipe.name
            ]
            summaries.append(
                {
                    "recipe_name": recipe.name,
                    "goal": recipe.goal,
                    "target_ref": recipe.target_ref,
                    "extracted": recipe_attempts,
                    "record_summaries": recipe_records,
                }
            )
        return summaries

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
