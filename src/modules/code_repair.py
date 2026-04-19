"""Code repair module stub."""

from __future__ import annotations

from src.execution.logging_utils import get_logger, log_kv
from src.schemas.core import CodeGeneratorOutput, CodeRepairResult, RepairProposal, VisualJudgeResult


class CodeRepair:
    """Produce a repair proposal and new code."""

    def __init__(self) -> None:
        """Initialize the module."""
        self.logger = get_logger(__name__)

    def run(
        self,
        generator_output: CodeGeneratorOutput,
        visual_judge_result: VisualJudgeResult,
    ) -> CodeRepairResult:
        """Return a minimal repaired code artifact."""
        proposal = RepairProposal(
            change_summary="Adjust chart rendering output to satisfy the judged request.",
            rationale=visual_judge_result.reasoning,
        )
        new_code = (
            generator_output.generated_code.rstrip()
            + "\n"
            + "def repair_notes():\n"
            + "    return 'mock repair applied'\n"
        )
        result = CodeRepairResult(repair_proposal=proposal, new_code=new_code)
        log_kv(self.logger, "code_repair_completed", new_code_length=len(new_code))
        return result
