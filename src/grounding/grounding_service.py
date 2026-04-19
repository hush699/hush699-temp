"""Grounding stub kept isolated from the rest of the system."""

from __future__ import annotations

from src.execution.logging_utils import get_logger, log_kv


class GroundingService:
    """Placeholder service for future grounding implementation."""

    def __init__(self) -> None:
        """Initialize the grounding service."""
        self.logger = get_logger(__name__)

    def run(self, chart_spec: str) -> str:
        """Return a placeholder grounding summary."""
        log_kv(self.logger, "grounding_stub_called", chart_spec_length=len(chart_spec))
        return "grounding_not_implemented"
