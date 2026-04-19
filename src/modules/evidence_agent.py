"""Evidence agent module stub."""

from __future__ import annotations

from typing import List

from src.execution.logging_utils import get_logger, log_kv
from src.schemas.core import EvidenceAgentResult, EvidenceItem, VerifiedToolOutput


class EvidenceAgent:
    """Build evidence only from verified tool outputs."""

    def __init__(self) -> None:
        """Initialize the module."""
        self.logger = get_logger(__name__)

    def run(
        self,
        evidence_goal: str,
        verified_tool_outputs: List[VerifiedToolOutput],
    ) -> EvidenceAgentResult:
        """Convert verified tool outputs into structured evidence items."""
        evidence_items = [
            EvidenceItem(
                summary=item.payload,
                source=f"{item.tool_name}:{item.verifier_note}",
            )
            for item in verified_tool_outputs
        ]
        result = EvidenceAgentResult(
            evidence_goal=evidence_goal,
            evidence_items=evidence_items,
        )
        log_kv(
            self.logger,
            "evidence_agent_completed",
            evidence_count=len(evidence_items),
        )
        return result
