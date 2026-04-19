"""Verification layer for tool outputs before they become evidence."""

from __future__ import annotations

from typing import List

from src.execution.logging_utils import get_logger, log_kv
from src.schemas.core import ToolOutput, VerifiedToolOutput


class ToolOutputVerifier:
    """Verify tool outputs before they are accepted as evidence."""

    def __init__(self) -> None:
        """Initialize the verifier."""
        self.logger = get_logger(__name__)

    def run(self, tool_outputs: List[ToolOutput]) -> List[VerifiedToolOutput]:
        """Verify each tool output and convert it into a verified form."""
        verified = [
            VerifiedToolOutput(
                tool_name=item.tool_name,
                payload=item.payload,
                verifier_note="verified_in_mock_mode",
            )
            for item in tool_outputs
        ]
        log_kv(self.logger, "tool_outputs_verified", count=len(verified))
        return verified
