"""Tests for the real code generator integration layer."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest

import matplotlib.pyplot as plt

from src.execution.config import (
    load_code_generator_config,
    load_dotenv_file,
    load_execution_model_enabled,
    load_execution_model_name,
    load_execution_temperature,
    load_planner_model_enabled,
    load_planner_model_name,
    load_planner_temperature,
)
from src.execution.model_client import ModelClient
from src.modules.code_generator import CodeGenerator
from src.schemas.core import GenerationRequest
from src.schemas.model import ImageContentPart, ModelRequest, ModelResponse


class FakeModelClient(ModelClient):
    """Simple fake model client for deterministic tests."""

    def __init__(self, content: str) -> None:
        """Store the fake response content."""
        self.content = content
        self.last_request: ModelRequest | None = None

    def generate(self, model_request: ModelRequest) -> ModelResponse:
        """Return a fixed response and keep the last request for assertions."""
        self.last_request = model_request
        return ModelResponse(
            model_name=model_request.model_name,
            content=self.content,
            raw_response=self.content,
        )


class CodeGeneratorTest(unittest.TestCase):
    """Verify prompt-to-schema behavior for the code generator."""

    def _write_test_png(self, dataset_name: str, png_name: str) -> None:
        """Create a minimal PNG fixture under the local data directory."""
        dataset_dir = os.path.join("data", dataset_name)
        os.makedirs(dataset_dir, exist_ok=True)
        figure, axis = plt.subplots(figsize=(1, 1))
        axis.plot([0, 1], [0, 1])
        axis.axis("off")
        figure.savefig(os.path.join(dataset_dir, png_name), bbox_inches="tight")
        plt.close(figure)

    def test_run_parses_structured_json(self) -> None:
        """CodeGenerator should return parsed output from a valid JSON response."""
        fake_client = FakeModelClient(
            '{"generated_code": "def render_chart():\\n    return 1"}'
        )
        self._write_test_png("test_dataset", "chart_001.png")
        with tempfile.TemporaryDirectory() as temp_dir:
            generator = CodeGenerator(
                model_client=fake_client,
                model_name="fake-model",
                output_dir=temp_dir,
            )

            result = generator.run(
                GenerationRequest(
                    chart_spec="line chart",
                    user_goal="show trend",
                    dataset_name="test_dataset",
                    source_png_name="chart_001.png",
                    experiment_name="exp_alpha",
                )
            )

            output_path = os.path.join(
                temp_dir,
                "exp_alpha",
                "chart_001",
                "direct_chart_001.py",
            )
            with open(output_path, encoding="utf-8") as saved_file:
                saved_code = saved_file.read()

            self.assertIn("def render_chart()", result.generated_code)
            self.assertTrue(os.path.exists(output_path))
            self.assertIn("def render_chart()", saved_code)
            self.assertEqual(result.saved_code_path, output_path)
            self.assertIsNotNone(fake_client.last_request)
            self.assertEqual(fake_client.last_request.model_name, "fake-model")
            self.assertIsInstance(fake_client.last_request.messages[1].content, list)
            image_part = fake_client.last_request.messages[1].content[-1]
            self.assertIsInstance(image_part, ImageContentPart)
            self.assertTrue(image_part.image_url.startswith("data:image/png;base64,"))

    def test_run_strips_markdown_fences(self) -> None:
        """CodeGenerator should strip markdown fences from generated code."""
        fake_client = FakeModelClient(
            '{"generated_code": "```python\\ndef render_chart():\\n    return 1\\n```"}'
        )
        self._write_test_png("test_dataset", "chart_002.png")
        with tempfile.TemporaryDirectory() as temp_dir:
            generator = CodeGenerator(
                model_client=fake_client,
                model_name="fake-model",
                output_dir=temp_dir,
            )

            result = generator.run(
                GenerationRequest(
                    chart_spec="line chart",
                    user_goal="show trend",
                    dataset_name="test_dataset",
                    source_png_name="chart_002.png",
                    experiment_name="exp_beta",
                )
            )

            self.assertEqual(result.generated_code, "def render_chart():\n    return 1\n")

    def test_run_raises_when_png_is_missing(self) -> None:
        """CodeGenerator should fail fast when the requested PNG does not exist."""
        fake_client = FakeModelClient(
            '{"generated_code": "def render_chart():\\n    return 1"}'
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            generator = CodeGenerator(
                model_client=fake_client,
                model_name="fake-model",
                output_dir=temp_dir,
            )

            with self.assertRaises(FileNotFoundError):
                generator.run(
                    GenerationRequest(
                        chart_spec="line chart",
                        user_goal="show trend",
                        dataset_name="missing_dataset",
                        source_png_name="missing.png",
                        experiment_name="exp_missing",
                    )
                )

    def test_run_raises_on_invalid_json(self) -> None:
        """CodeGenerator should fail fast on non-JSON model output."""
        fake_client = FakeModelClient("not-json")
        self._write_test_png("test_dataset", "chart_003.png")
        with tempfile.TemporaryDirectory() as temp_dir:
            generator = CodeGenerator(
                model_client=fake_client,
                model_name="fake-model",
                output_dir=temp_dir,
            )

            with self.assertRaises(ValueError):
                generator.run(
                    GenerationRequest(
                        chart_spec="line chart",
                        user_goal="show trend",
                        dataset_name="test_dataset",
                        source_png_name="chart_003.png",
                        experiment_name="exp_gamma",
                    )
                )


class ConfigLoadingTest(unittest.TestCase):
    """Verify environment-backed configuration behavior."""

    def test_load_dotenv_file_sets_missing_values(self) -> None:
        """Dotenv loading should populate unset environment variables."""
        previous_name = os.environ.pop("CHARTCRAFT_MODEL_NAME", None)
        previous_key = os.environ.pop("CHARTCRAFT_MODEL_API_KEY", None)
        try:
            with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as handle:
                handle.write("CHARTCRAFT_MODEL_NAME=test-model\n")
                handle.write("CHARTCRAFT_MODEL_API_KEY=test-key\n")
                temp_path = handle.name

            load_dotenv_file(temp_path)

            self.assertEqual(os.environ.get("CHARTCRAFT_MODEL_NAME"), "test-model")
            self.assertEqual(os.environ.get("CHARTCRAFT_MODEL_API_KEY"), "test-key")
        finally:
            os.environ.pop("CHARTCRAFT_MODEL_NAME", None)
            os.environ.pop("CHARTCRAFT_MODEL_API_KEY", None)
            if previous_name is not None:
                os.environ["CHARTCRAFT_MODEL_NAME"] = previous_name
            if previous_key is not None:
                os.environ["CHARTCRAFT_MODEL_API_KEY"] = previous_key
            if "temp_path" in locals() and os.path.exists(temp_path):
                os.unlink(temp_path)

    def test_missing_required_env_raises(self) -> None:
        """Loading config should fail when model settings are absent."""
        previous_name = os.environ.pop("CHARTCRAFT_MODEL_NAME", None)
        previous_key = os.environ.pop("CHARTCRAFT_MODEL_API_KEY", None)
        previous_cwd = os.getcwd()
        temp_dir = tempfile.mkdtemp()
        try:
            os.chdir(temp_dir)
            with self.assertRaises(ValueError):
                load_code_generator_config()
        finally:
            os.chdir(previous_cwd)
            shutil.rmtree(temp_dir, ignore_errors=True)
            if previous_name is not None:
                os.environ["CHARTCRAFT_MODEL_NAME"] = previous_name
            if previous_key is not None:
                os.environ["CHARTCRAFT_MODEL_API_KEY"] = previous_key

    def test_planner_model_name_falls_back_to_default_model_name(self) -> None:
        """Planner model should fall back to CHARTCRAFT_MODEL_NAME when unset."""
        previous_planner = os.environ.pop("CHARTCRAFT_PLANNER_MODEL_NAME", None)
        previous_default = os.environ.get("CHARTCRAFT_MODEL_NAME")
        try:
            os.environ["CHARTCRAFT_PLANNER_MODEL_NAME"] = ""
            os.environ["CHARTCRAFT_MODEL_NAME"] = "default-model"
            self.assertEqual(load_planner_model_name(), "default-model")
        finally:
            os.environ.pop("CHARTCRAFT_PLANNER_MODEL_NAME", None)
            os.environ.pop("CHARTCRAFT_MODEL_NAME", None)
            if previous_default is not None:
                os.environ["CHARTCRAFT_MODEL_NAME"] = previous_default
            if previous_planner is not None:
                os.environ["CHARTCRAFT_PLANNER_MODEL_NAME"] = previous_planner

    def test_planner_temperature_falls_back_to_default_temperature(self) -> None:
        """Planner temperature should fall back to CHARTCRAFT_MODEL_TEMPERATURE."""
        previous_planner_temp = os.environ.pop("CHARTCRAFT_PLANNER_TEMPERATURE", None)
        previous_default_temp = os.environ.get("CHARTCRAFT_MODEL_TEMPERATURE")
        try:
            os.environ["CHARTCRAFT_PLANNER_TEMPERATURE"] = ""
            os.environ["CHARTCRAFT_MODEL_TEMPERATURE"] = "0.25"
            self.assertAlmostEqual(load_planner_temperature(), 0.25)
        finally:
            os.environ.pop("CHARTCRAFT_PLANNER_TEMPERATURE", None)
            os.environ.pop("CHARTCRAFT_MODEL_TEMPERATURE", None)
            if previous_default_temp is not None:
                os.environ["CHARTCRAFT_MODEL_TEMPERATURE"] = previous_default_temp
            if previous_planner_temp is not None:
                os.environ["CHARTCRAFT_PLANNER_TEMPERATURE"] = previous_planner_temp

    def test_planner_model_enabled_defaults_to_false(self) -> None:
        """Planner model switch should be opt-in by default."""
        previous_enabled = os.environ.pop("CHARTCRAFT_ENABLE_PLANNER_MODEL", None)
        try:
            os.environ["CHARTCRAFT_ENABLE_PLANNER_MODEL"] = "0"
            self.assertFalse(load_planner_model_enabled())
            os.environ["CHARTCRAFT_ENABLE_PLANNER_MODEL"] = "true"
            self.assertTrue(load_planner_model_enabled())
        finally:
            os.environ.pop("CHARTCRAFT_ENABLE_PLANNER_MODEL", None)
            if previous_enabled is not None:
                os.environ["CHARTCRAFT_ENABLE_PLANNER_MODEL"] = previous_enabled

    def test_execution_model_name_falls_back_to_default_model_name(self) -> None:
        """Execution model should fall back to CHARTCRAFT_MODEL_NAME when unset."""
        previous_execution = os.environ.pop("CHARTCRAFT_EXECUTION_MODEL_NAME", None)
        previous_default = os.environ.get("CHARTCRAFT_MODEL_NAME")
        try:
            os.environ["CHARTCRAFT_EXECUTION_MODEL_NAME"] = ""
            os.environ["CHARTCRAFT_MODEL_NAME"] = "default-exec-model"
            self.assertEqual(load_execution_model_name(), "default-exec-model")
        finally:
            os.environ.pop("CHARTCRAFT_EXECUTION_MODEL_NAME", None)
            os.environ.pop("CHARTCRAFT_MODEL_NAME", None)
            if previous_default is not None:
                os.environ["CHARTCRAFT_MODEL_NAME"] = previous_default
            if previous_execution is not None:
                os.environ["CHARTCRAFT_EXECUTION_MODEL_NAME"] = previous_execution

    def test_execution_temperature_falls_back_to_default_temperature(self) -> None:
        """Execution temperature should fall back to CHARTCRAFT_MODEL_TEMPERATURE."""
        previous_execution_temp = os.environ.pop("CHARTCRAFT_EXECUTION_TEMPERATURE", None)
        previous_default_temp = os.environ.get("CHARTCRAFT_MODEL_TEMPERATURE")
        try:
            os.environ["CHARTCRAFT_EXECUTION_TEMPERATURE"] = ""
            os.environ["CHARTCRAFT_MODEL_TEMPERATURE"] = "0.35"
            self.assertAlmostEqual(load_execution_temperature(), 0.35)
        finally:
            os.environ.pop("CHARTCRAFT_EXECUTION_TEMPERATURE", None)
            os.environ.pop("CHARTCRAFT_MODEL_TEMPERATURE", None)
            if previous_default_temp is not None:
                os.environ["CHARTCRAFT_MODEL_TEMPERATURE"] = previous_default_temp
            if previous_execution_temp is not None:
                os.environ["CHARTCRAFT_EXECUTION_TEMPERATURE"] = previous_execution_temp

    def test_execution_model_enabled_defaults_to_false(self) -> None:
        """Execution model switch should be opt-in by default."""
        previous_enabled = os.environ.pop("CHARTCRAFT_ENABLE_EXECUTION_MODEL", None)
        try:
            os.environ["CHARTCRAFT_ENABLE_EXECUTION_MODEL"] = "0"
            self.assertFalse(load_execution_model_enabled())
            os.environ["CHARTCRAFT_ENABLE_EXECUTION_MODEL"] = "true"
            self.assertTrue(load_execution_model_enabled())
        finally:
            os.environ.pop("CHARTCRAFT_ENABLE_EXECUTION_MODEL", None)
            if previous_enabled is not None:
                os.environ["CHARTCRAFT_ENABLE_EXECUTION_MODEL"] = previous_enabled
