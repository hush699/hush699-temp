"""Tests for EvidenceAgent behavior."""

from __future__ import annotations

import unittest

from src.modules.evidence_agent import EvidenceAgent
from src.schemas.core import VerifiedToolOutput


class EvidenceAgentTest(unittest.TestCase):
    """Verify EvidenceAgent builds stable evidence items."""

    def test_run_builds_items_from_verified_outputs(self) -> None:
        """Verified outputs should become evidence items with normalized summaries."""
        module = EvidenceAgent()
        result = module.run(
            evidence_goal="check legend ordering",
            verified_tool_outputs=[
                VerifiedToolOutput(
                    tool_name="mock_visual_inspector",
                    payload="  legend labels are reversed  ",
                    verifier_note="verified_in_mock_mode",
                )
            ],
        )

        self.assertEqual(result.evidence_goal, "check legend ordering")
        self.assertEqual(len(result.evidence_items), 1)
        self.assertEqual(
            result.evidence_items[0].summary,
            "[verified] legend labels are reversed",
        )
        self.assertEqual(
            result.evidence_items[0].source,
            "mock_visual_inspector:verified_in_mock_mode",
        )

    def test_run_uses_goal_only_fallback_when_no_valid_outputs(self) -> None:
        """Fallback evidence should be emitted when verified outputs are missing or empty."""
        module = EvidenceAgent()
        result = module.run(
            evidence_goal="collect bar alignment evidence",
            verified_tool_outputs=[
                VerifiedToolOutput(
                    tool_name="mock_visual_inspector",
                    payload="   ",
                    verifier_note="verified_in_mock_mode",
                )
            ],
        )

        self.assertEqual(len(result.evidence_items), 1)
        self.assertEqual(
            result.evidence_items[0].summary,
            "[goal-only] collect bar alignment evidence",
        )
        self.assertEqual(
            result.evidence_items[0].source,
            "evidence_agent:fallback_no_verified_output",
        )


if __name__ == "__main__":
    unittest.main()

