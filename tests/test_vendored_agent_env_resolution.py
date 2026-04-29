"""Tests for vendored Agent environment-variable resolution."""

from __future__ import annotations

import os
from pathlib import Path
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

    def test_unlisted_remote_model_uses_chartcraft_openai_compatible_envs(self) -> None:
        """Remote model names should be controlled by envs, not an allowlist."""
        with patch.dict(
            os.environ,
            {
                "CHARTCRAFT_MODEL_API_KEY": "chartcraft-key",
                "CHARTCRAFT_MODEL_BASE_URL": "https://chartcraft.example/v1",
            },
            clear=True,
        ):
            with patch("openai.OpenAI") as mock_openai_class, patch("dotenv.load_dotenv"):
                agent = _DummyAgent("DummyAgent", "gpt-5.4")
            mock_openai_class.assert_called_once_with(
                api_key="chartcraft-key",
                base_url="https://chartcraft.example/v1",
            )
            self.assertTrue(agent._uses_openai_compatible_endpoint("gpt-5.4"))

    def test_unlisted_remote_model_supports_multi_image_generation(self) -> None:
        """Multi-image judge calls should not reject env-selected model names."""
        with patch.dict(
            os.environ,
            {
                "CHARTCRAFT_MODEL_API_KEY": "chartcraft-key",
                "CHARTCRAFT_MODEL_BASE_URL": "https://chartcraft.example/v1",
            },
            clear=True,
        ):
            with patch("openai.OpenAI") as mock_openai_class, patch("dotenv.load_dotenv"):
                mock_client = mock_openai_class.return_value
                mock_choice = mock_client.chat.completions.create.return_value.choices[0]
                mock_choice.message.content = "judge response"
                agent = _DummyAgent("DummyAgent", "gpt-5.4")

                test_dir = Path("output/test/vendored_agent_env_resolution")
                test_dir.mkdir(parents=True, exist_ok=True)
                image_a = test_dir / "image_a.png"
                image_b = test_dir / "image_b.png"
                image_a.write_bytes(b"fake-png-a")
                image_b.write_bytes(b"fake-png-b")
                result = agent.multi_image_v2t_generate(
                    "compare",
                    [str(image_a), str(image_b)],
                )

            self.assertEqual(result, "judge response")
            mock_client.chat.completions.create.assert_called_once()
            self.assertEqual(
                mock_client.chat.completions.create.call_args.kwargs["model"],
                "gpt-5.4",
            )


if __name__ == "__main__":
    unittest.main()
