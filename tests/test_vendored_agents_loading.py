"""Tests for vendored-agent loading in judge and repair modules."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from src.modules.code_repair import CodeRepair
from src.modules.visual_judge import VisualJudge


class VendoredAgentsLoadingTest(unittest.TestCase):
    """Validate that model-enabled modules load local vendored agents."""

    def test_visual_judge_loads_vendored_mm_judge_agent(self) -> None:
        """VisualJudge should instantiate local `agents.MMJudgeAgent`."""
        with patch("agents.MMJudgeAgent.MMJudgeAgent") as mock_agent_class:
            VisualJudge(model_name="fake-model", enable_model=True)
        mock_agent_class.assert_called_once_with("fake-model")

    def test_code_repair_loads_vendored_revision_agent(self) -> None:
        """CodeRepair should instantiate local `agents.RevisionAgent`."""
        with patch("agents.RevisionAgent.RevisionAgent") as mock_agent_class:
            CodeRepair(model_name="fake-model", enable_model=True)
        mock_agent_class.assert_called_once_with("fake-model")


if __name__ == "__main__":
    unittest.main()
