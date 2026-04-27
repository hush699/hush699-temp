"""Core dataclass schemas for the chart repair pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List


@dataclass(slots=True)
class GenerationRequest:
    """Input required to start the chart repair pipeline."""

    chart_spec: str
    user_goal: str
    dataset_name: str = ""
    source_png_name: str = "input_chart.png"
    experiment_name: str = "default_exp"


@dataclass(slots=True)
class CodeGeneratorOutput:
    """Initial code emitted by the code generator stage."""

    generated_code: str
    saved_code_path: str
    source_image_path: str


@dataclass(slots=True)
class CodeExecutionResult:
    """Structured result of executing generated code in a sandboxed subprocess."""

    success: bool
    rendered_image_path: str
    comparison_image_path: str
    stdout: str
    stderr: str
    return_code: int


@dataclass(slots=True)
class TriageRequest:
    """Input contract for the initial triage model call."""

    task_id: str
    comparison_image_path: str
    execution_summary: str


@dataclass(slots=True)
class TriageEvidenceGoal:
    """Structured evidence goal selected by the triage model."""

    target_ref: str
    evidence_type: str
    reason: str
    priority: int


@dataclass(slots=True)
class InitialTriageResult:
    """Structured triage output without bbox information."""

    route: str
    reason: str
    issue_summary: str
    evidence_goal: str
    suspected_failure_mode: str
    image_mode: str = "unknown"
    evidence_goals: List[TriageEvidenceGoal] = field(default_factory=list)


@dataclass(slots=True)
class ToolOutput:
    """Raw output produced by an external or stubbed tool."""

    tool_name: str
    payload: str


@dataclass(slots=True)
class ToolRunRequest:
    """Structured request for one tool execution round."""

    evidence_goal: str
    case_dir: str
    png_stem: str
    gt_image_path: str
    generated_image_path: str = ""


@dataclass(slots=True)
class VerifiedToolOutput:
    """Tool output that has passed verification."""

    tool_name: str
    payload: str
    verifier_note: str


@dataclass(slots=True)
class ImageContext:
    """Image references and lightweight metadata for planning."""

    gt_image_path: str = ""
    generated_image_path: str = ""
    comparison_image_path: str = ""


@dataclass(slots=True)
class PlanningConstraints:
    """Boundaries used by planner and execution loop."""

    max_steps: int = 3
    max_attempts_per_step: int = 3
    allow_segmentation: bool = True


@dataclass(slots=True)
class EvidenceAgentRequest:
    """Structured request contract for one evidence-agent execution."""

    evidence_goal: str
    triage_route: str
    triage_reason: str
    issue_summary: str
    case_dir: str
    png_stem: str
    triage_artifact_path: str
    triage_evidence_goals: List[TriageEvidenceGoal] = field(default_factory=list)
    gt_image_path: str = ""
    generated_image_path: str = ""
    max_rounds: int = 1
    round_index: int = 1
    available_tools: List[str] = field(default_factory=list)
    image_context: ImageContext = field(default_factory=ImageContext)
    planning_constraints: PlanningConstraints = field(default_factory=PlanningConstraints)
    verified_tool_outputs: List[VerifiedToolOutput] = field(default_factory=list)


@dataclass(slots=True)
class EvidencePlannerInput:
    """Structured input passed to the model-driven evidence planner."""

    route: str
    evidence_goals: List[TriageEvidenceGoal] = field(default_factory=list)
    available_tools: List[str] = field(default_factory=list)
    tool_registry_specs: List[dict[str, Any]] = field(default_factory=list)
    constraints: PlanningConstraints = field(default_factory=PlanningConstraints)
    image_context: ImageContext = field(default_factory=ImageContext)


@dataclass(slots=True)
class EvidencePlanStep:
    """One planned tool step for evidence collection."""

    step_id: str
    tool_name: str
    purpose: str
    target_ref: str = ""
    requires_grounding: bool = False
    recipe_name: str = ""


@dataclass(slots=True)
class RecipePlanItem:
    """One recipe-level planning unit with explicit target and goal."""

    name: str
    target_ref: str = ""
    goal: str = ""


@dataclass(slots=True)
class EvidencePlan:
    """Ordered tool plan produced by the evidence planner."""

    evidence_goal: str
    recipes: List[RecipePlanItem] = field(default_factory=list)
    steps: List[EvidencePlanStep] = field(default_factory=list)


@dataclass(slots=True)
class GroundingRequest:
    """Input used to resolve per-step grounding parameters."""

    step: EvidencePlanStep
    evidence_goal: str
    gt_image_path: str
    generated_image_path: str
    accepted_attempts: List["ToolExecutionAttempt"] = field(default_factory=list)


@dataclass(slots=True)
class GroundingResult:
    """Grounding output for one step."""

    status: str
    region_type: str
    bbox_xyxy_norm: List[float] = field(default_factory=list)
    reason: str = ""


@dataclass(slots=True)
class ToolExecutionAttempt:
    """One tool execution attempt with verification status."""

    step_id: str
    tool_name: str
    purpose: str
    attempt_index: int
    accepted: bool
    verifier_note: str
    payload: str
    artifact_paths: List[str] = field(default_factory=list)
    error: str = ""
    decision_mode: str = ""
    decision_why: str = ""
    decision_tool_name: str = ""
    decision_tool_args: dict[str, Any] = field(default_factory=dict)
    decision_raw_response: str = ""
    recipe_name: str = ""


@dataclass(slots=True)
class ExecutionStepHistoryItem:
    """Compact history record passed back into the execution step model."""

    attempt_index: int
    tool_name: str
    accepted: bool
    verifier_note: str
    error: str = ""


@dataclass(slots=True)
class ExecutionStepModelInput:
    """Structured input for model-guided tool argument generation."""

    step: EvidencePlanStep
    target_ref: str
    tool_contract: dict[str, Any] = field(default_factory=dict)
    history: List[ExecutionStepHistoryItem] = field(default_factory=list)
    last_error: str = ""


@dataclass(slots=True)
class ExecutionStepModelOutput:
    """Structured output produced by the execution step model."""

    tool_name: str
    tool_args: dict[str, Any] = field(default_factory=dict)
    why: str = ""
    need_retry: bool = True
    decision_mode: str = ""
    raw_response: str = ""


@dataclass(slots=True)
class EvidenceRecord:
    """Standardized evidence record for downstream judging."""

    summary: str
    source: str
    artifact_paths: List[str] = field(default_factory=list)
    measurement_metadata: dict[str, Any] = field(default_factory=dict)
    verification_status: str = "accepted"
    recipe_name: str = ""


@dataclass(slots=True)
class EvidenceItem:
    """Evidence item used by downstream judge and repair modules."""

    summary: str
    source: str


@dataclass(slots=True)
class EvidenceAgentResult:
    """Evidence agent output built from verified evidence inputs."""

    evidence_goal: str
    evidence_items: List[EvidenceItem] = field(default_factory=list)
    evidence_plan: EvidencePlan | None = None
    evidence_records: List[EvidenceRecord] = field(default_factory=list)
    step_attempts: List[ToolExecutionAttempt] = field(default_factory=list)
    recipe_results: List[dict[str, Any]] = field(default_factory=list)
    execution_stats: dict[str, Any] = field(default_factory=dict)
    evidence_artifact_path: str = ""


@dataclass(slots=True)
class VisualJudgeRequest:
    """Complete input package for multimodal visual judging."""

    generator_output: CodeGeneratorOutput
    execution_result: CodeExecutionResult
    triage_result: InitialTriageResult
    evidence_result: EvidenceAgentResult


@dataclass(slots=True)
class VisualJudgeResult:
    """Assessment of whether the current code appears correct."""

    verdict: str
    reasoning: str
    should_repair: bool
    diagnosis: dict[str, Any] = field(default_factory=dict)
    repair_targets: List[dict[str, Any]] = field(default_factory=list)
    raw_response: str = ""


@dataclass(slots=True)
class CodeRepairRequest:
    """Complete input package for model-backed code repair."""

    generator_output: CodeGeneratorOutput
    execution_result: CodeExecutionResult
    visual_judge_result: VisualJudgeResult


@dataclass(slots=True)
class RepairProposal:
    """Structured proposal describing the intended code repair."""

    change_summary: str
    rationale: str


@dataclass(slots=True)
class CodeRepairResult:
    """Output required from the repair module."""

    repair_proposal: RepairProposal
    new_code: str
    raw_response: str = ""
    prompt: str = ""


@dataclass(slots=True)
class PostRepairJudgeResult:
    """Mandatory post-repair review result."""

    verdict: str
    reasoning: str
    passed: bool


@dataclass(slots=True)
class PipelineRunResult:
    """Complete output of one minimal pipeline execution."""

    generator_output: CodeGeneratorOutput
    execution_result: CodeExecutionResult
    triage_result: InitialTriageResult
    evidence_result: EvidenceAgentResult
    visual_judge_result: VisualJudgeResult
    repair_result: CodeRepairResult
    post_repair_result: PostRepairJudgeResult
    repaired_execution_result: CodeExecutionResult | None = None
