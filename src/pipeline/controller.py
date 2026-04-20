"""Pipeline controller that owns module execution order."""

from __future__ import annotations

from pathlib import Path

from src.execution.code_runner import CodeRunner
from src.execution.logging_utils import get_logger, log_kv
from src.execution.triage_artifact_io import (
    resolve_triage_output_path,
    save_triage_result,
)
from src.memory.evidence_memory import EvidenceMemory
from src.memory.repair_memory import RepairMemory
from src.modules.code_generator import CodeGenerator
from src.modules.code_repair import CodeRepair
from src.modules.evidence_agent import EvidenceAgent
from src.modules.initial_triage import InitialTriage
from src.modules.post_repair_judge import PostRepairJudge
from src.modules.visual_judge import VisualJudge
from src.schemas.core import GenerationRequest, PipelineRunResult, ToolRunRequest
from src.tools.tool_runner import ToolRunner
from src.verification.tool_output_verifier import ToolOutputVerifier


class PipelineController:
    """Own the fixed module sequencing for the chart repair pipeline."""

    def __init__(
        self,
        code_generator: CodeGenerator,
        code_runner: CodeRunner,
        initial_triage: InitialTriage,
        tool_runner: ToolRunner,
        tool_output_verifier: ToolOutputVerifier,
        evidence_agent: EvidenceAgent,
        visual_judge: VisualJudge,
        code_repair: CodeRepair,
        post_repair_judge: PostRepairJudge,
        evidence_memory: EvidenceMemory,
        repair_memory: RepairMemory,
    ) -> None:
        """Initialize the controller with explicit module dependencies."""
        self.code_generator = code_generator
        self.code_runner = code_runner
        self.initial_triage = initial_triage
        self.tool_runner = tool_runner
        self.tool_output_verifier = tool_output_verifier
        self.evidence_agent = evidence_agent
        self.visual_judge = visual_judge
        self.code_repair = code_repair
        self.post_repair_judge = post_repair_judge
        self.evidence_memory = evidence_memory
        self.repair_memory = repair_memory
        self.logger = get_logger(__name__)

    def run(self, request: GenerationRequest) -> PipelineRunResult:
        """Execute the smallest working version of the fixed pipeline."""
        log_kv(self.logger, "pipeline_started", user_goal=request.user_goal)
        generator_output = self.code_generator.run(request)
        execution_result = self.code_runner.run(generator_output)
        triage_result = self.initial_triage.run(generator_output, execution_result)
        triage_output_path = resolve_triage_output_path(generator_output.saved_code_path)
        save_triage_result(triage_output_path, triage_result)
        if triage_result.route == "tool_assisted":
            case_dir = Path(generator_output.saved_code_path).parent
            code_stem = Path(generator_output.saved_code_path).stem
            png_stem = code_stem[len("direct_") :] if code_stem.startswith("direct_") else code_stem
            tool_gt_image_path = self._resolve_tool_gt_image_path(request, generator_output.source_image_path)
            tool_outputs = self.tool_runner.run(
                ToolRunRequest(
                    evidence_goal=triage_result.evidence_goal,
                    case_dir=str(case_dir),
                    png_stem=png_stem,
                    gt_image_path=tool_gt_image_path,
                    generated_image_path=execution_result.rendered_image_path,
                )
            )
            verified_outputs = self.tool_output_verifier.run(tool_outputs)
        else:
            verified_outputs = []
        evidence_result = self.evidence_agent.run(
            triage_result.evidence_goal,
            verified_outputs,
        )
        self.evidence_memory.add_items(evidence_result.evidence_items)
        visual_judge_result = self.visual_judge.run(triage_result, evidence_result)
        repair_result = self.code_repair.run(generator_output, visual_judge_result)
        self.repair_memory.add_proposal(repair_result.repair_proposal)
        post_repair_result = self.post_repair_judge.run(repair_result)
        log_kv(
            self.logger,
            "pipeline_completed",
            post_repair_passed=post_repair_result.passed,
            triage_output_path=str(triage_output_path),
        )
        return PipelineRunResult(
            generator_output=generator_output,
            execution_result=execution_result,
            triage_result=triage_result,
            evidence_result=evidence_result,
            visual_judge_result=visual_judge_result,
            repair_result=repair_result,
            post_repair_result=post_repair_result,
        )

    def _resolve_tool_gt_image_path(
        self,
        request: GenerationRequest,
        fallback_path: str,
    ) -> str:
        """Resolve tool GT input by preferring direct datasets over customized datasets."""
        source_png_name = Path(request.source_png_name).name
        candidates = []
        if request.dataset_name.startswith("customized_"):
            suffix = request.dataset_name[len("customized_") :]
            candidates.append(Path("data") / f"direct_{suffix}" / source_png_name)
        candidates.append(Path("data") / "direct_1800" / source_png_name)
        for candidate in candidates:
            if candidate.exists():
                return str(candidate)
        return fallback_path
