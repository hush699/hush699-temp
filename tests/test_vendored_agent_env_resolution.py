"""Tests for vendored Agent environment-variable resolution."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from agents.Agent import Agent


class _DummyAgent(Agent):
    """Minimal concrete agent for testing base Agent behavior."""

    def act(self, *args, **kwargs):  # pragma: no cover - not used in tests
        return None


class VendoredAgentEnvResolutionTest(unittest.TestCase):
    """Validate API key/base URL env precedence for vendored agents."""

    def test_chartcraft_envs_are_preferred_when_no_explicit_override(self) -> None:
        """`CHARTCRAFT_*` should win over legacy OPENAI/DASHSCOPE vars."""
        with patch.dict(
            os.environ,
            {
                "CHARTCRAFT_MODEL_API_KEY": "chartcraft-key",
                "CHARTCRAFT_MODEL_BASE_URL": "https://chartcraft.example/v1",
                "OPENAI_API_KEY": "openai-key",
                "DASHSCOPE_API_KEY": "dashscope-key",
                "DASHSCOPE_BASE_URL": "https://dashscope.example/v1",
            },
            clear=True,
        ):
            with patch("openai.OpenAI") as mock_openai_class, patch("dotenv.load_dotenv"):
                _DummyAgent("DummyAgent", "gpt-4o-2024-11-20")
            mock_openai_class.assert_called_once_with(
                api_key="chartcraft-key",
                base_url="https://chartcraft.example/v1",
            )

    def test_explicit_api_key_env_still_overrides_chartcraft_default(self) -> None:
        """`api_key_env` config should remain highest priority for API key."""
        with patch.dict(
            os.environ,
            {
                "CHARTCRAFT_MODEL_API_KEY": "chartcraft-key",
                "CHARTCRAFT_MODEL_BASE_URL": "https://chartcraft.example/v1",
                "MY_CUSTOM_KEY": "custom-key",
            },
            clear=True,
        ):
            with patch("openai.OpenAI") as mock_openai_class, patch("dotenv.load_dotenv"):
                _DummyAgent(
                    "DummyAgent",
                    "gpt-4o-2024-11-20",
                    api_key_env="MY_CUSTOM_KEY",
                )
            mock_openai_class.assert_called_once_with(
                api_key="custom-key",
                base_url="https://chartcraft.example/v1",
            )


if __name__ == "__main__":
    unittest.main()

