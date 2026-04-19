"""Visual judge module stub."""

from __future__ import annotations

from src.execution.logging_utils import get_logger, log_kv
from src.schemas.core import EvidenceAgentResult, InitialTriageResult, VisualJudgeResult


class VisualJudge:
    """Evaluate evidence without calling tools directly."""

    def __init__(self) -> None:
        """Initialize the module."""
        self.logger = get_logger(__name__)

    def run(
        self,
        triage_result: InitialTriageResult,
        evidence_result: EvidenceAgentResult,
    ) -> VisualJudgeResult:
        """Return a deterministic judgment that triggers one repair round."""
        reasoning = (
            f"Triage issue: {triage_result.issue_summary} "
            f"| evidence items: {len(evidence_result.evidence_items)}"
        )
        result = VisualJudgeResult(
            verdict="repair_required",
            reasoning=reasoning,
            should_repair=True,
        )
        log_kv(self.logger, "visual_judge_completed", verdict=result.verdict)
        return result
