"""Core dataclass schemas for the chart repair pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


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
class EvidenceItem:
    """Evidence item used by downstream judge and repair modules."""

    summary: str
    source: str


@dataclass(slots=True)
class EvidenceAgentResult:
    """Evidence agent output built from verified evidence inputs."""

    evidence_goal: str
    evidence_items: List[EvidenceItem] = field(default_factory=list)


@dataclass(slots=True)
class VisualJudgeResult:
    """Assessment of whether the current code appears correct."""

    verdict: str
    reasoning: str
    should_repair: bool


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
