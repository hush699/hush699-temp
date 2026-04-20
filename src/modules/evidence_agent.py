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
        evidence_items: List[EvidenceItem] = []
        used_fallback = False
        for item in verified_tool_outputs:
            normalized_payload = item.payload.strip()
            if not normalized_payload:
                continue
            evidence_items.append(
                EvidenceItem(
                    summary=f"[verified] {normalized_payload}",
                    source=f"{item.tool_name}:{item.verifier_note}",
                )
            )
        if not evidence_items:
            used_fallback = True
            evidence_items.append(
                EvidenceItem(
                    summary=f"[goal-only] {evidence_goal}",
                    source="evidence_agent:fallback_no_verified_output",
                )
            )
        result = EvidenceAgentResult(
            evidence_goal=evidence_goal,
            evidence_items=evidence_items,
        )
        log_kv(
            self.logger,
            "evidence_agent_completed",
            evidence_count=len(evidence_items),
            used_fallback=used_fallback,
        )
        return result
