"""Stub tool execution for the smallest working pipeline."""

from __future__ import annotations

from typing import List

from src.execution.logging_utils import get_logger, log_kv
from src.schemas.core import ToolOutput


class ToolRunner:
    """Execute stubbed tools for evidence gathering."""

    def __init__(self) -> None:
        """Initialize the tool runner."""
        self.logger = get_logger(__name__)

    def run(self, evidence_goal: str) -> List[ToolOutput]:
        """Return deterministic stub tool outputs for a single evidence goal."""
        outputs = [
            ToolOutput(
                tool_name="mock_visual_inspector",
                payload=f"Stub observation for evidence goal: {evidence_goal}",
            )
        ]
        log_kv(self.logger, "tool_runner_completed", evidence_goal=evidence_goal)
        return outputs
