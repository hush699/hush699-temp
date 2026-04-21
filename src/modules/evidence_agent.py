"""Evidence agent with planner, execution loop, formatter, and memory."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.execution.config import (
    load_code_generator_config,
    load_planner_model_enabled,
    load_planner_model_name,
    load_planner_temperature,
)
from src.execution.logging_utils import get_logger, log_kv
from src.execution.model_client import ModelClient, OpenAICompatibleModelClient
from src.memory.evidence_memory import EvidenceMemory
from src.prompts.evidence_planner_prompt import EvidencePlannerPromptBuilder
from src.schemas.core import (
    EvidenceAgentRequest,
    EvidenceAgentResult,
    EvidenceItem,
    EvidencePlan,
    EvidencePlanStep,
    EvidencePlannerInput,
    EvidenceRecord,
    GroundingRequest,
    GroundingResult,
    ToolExecutionAttempt,
    ToolOutput,
    ToolRunRequest,
    VerifiedToolOutput,
)
from src.schemas.model import ModelRequest
from src.tools.segment_from_bbox import SegmentFromBboxTool
from src.tools.tool_runner import ToolRunner
from src.tools.tool_registry import ToolRegistry, build_default_tool_registry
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
        segment_spec = self.tool_registry.get("segment_from_bbox")
        if (
            planner_input.route == "tool_assisted"
            and segment_spec
            and segment_spec.name in available
            and planner_input.constraints.allow_segmentation
            and any(keyword in goal_lower for keyword in ["segment", "region", "mask"])
        ):
            steps.append(
                EvidencePlanStep(
                    step_id="step_2_segment",
                    tool_name=segment_spec.name,
                    purpose=segment_spec.description,
                    target_ref="region",
                    requires_grounding=segment_spec.requires_grounding,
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
        grounding_adapter: GroundingAdapter | None = None,
        max_attempts_per_step: int = 2,
    ) -> None:
        """Initialize loop dependencies."""
        self.tool_runner = tool_runner
        self.tool_output_verifier = tool_output_verifier
        self.segment_tool = segment_tool
        self.tool_registry = tool_registry
        self.grounding_adapter = grounding_adapter or GroundingAdapter()
        self.max_attempts_per_step = max_attempts_per_step
        self.logger = get_logger(__name__)

    def run(
        self,
        request: EvidenceAgentRequest,
        plan: EvidencePlan,
        memory: EvidenceMemory,
    ) -> list[ToolExecutionAttempt]:
        """Execute steps in order and record attempts."""
        attempts: list[ToolExecutionAttempt] = []
        max_attempts = max(1, request.planning_constraints.max_attempts_per_step)
        for step in plan.steps:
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
                tool_outputs = self._run_step_tool(request, step, grounding)
                verified = self.tool_output_verifier.run(tool_outputs)
                attempt = self._build_attempt(step, attempt_index, verified)
                attempts.append(attempt)
                memory.record_attempt(attempt)
                if attempt.accepted:
                    break
        log_kv(
            self.logger,
            "tool_execution_loop_completed",
            step_count=len(plan.steps),
            attempt_count=len(attempts),
        )
        return attempts

    def _run_step_tool(
        self,
        request: EvidenceAgentRequest,
        step: EvidencePlanStep,
        grounding: GroundingResult,
    ) -> list[ToolOutput]:
        """Run one planned tool step and emit raw tool outputs."""
        if step.tool_name == "nemotron_bbox_ocr_tool":
            return self.tool_runner.run(
                ToolRunRequest(
                    evidence_goal=request.evidence_goal,
                    case_dir=request.case_dir,
                    png_stem=request.png_stem,
                    gt_image_path=request.gt_image_path,
                    generated_image_path=request.generated_image_path,
                )
            )
        if step.tool_name == "segment_from_bbox":
            output_dir = Path(request.case_dir) / "tool_history" / f"segment_{request.png_stem}"
            result = self.segment_tool.run(
                image_path=request.gt_image_path,
                bbox_xyxy_norm=grounding.bbox_xyxy_norm or [0.0, 0.0, 1.0, 1.0],
                output_dir=str(output_dir),
                label=step.step_id,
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
            return [ToolOutput(tool_name=step.tool_name, payload=payload)]
        return [ToolOutput(tool_name=step.tool_name, payload="")]

    def _build_attempt(
        self,
        step: EvidencePlanStep,
        attempt_index: int,
        verified: list[VerifiedToolOutput],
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
