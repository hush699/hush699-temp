"""Code generator module with model-backed generation support."""

from __future__ import annotations

import base64
import json
from pathlib import Path

from src.execution.config import load_code_generator_config
from src.execution.model_client import ModelClient, OpenAICompatibleModelClient
from src.execution.logging_utils import get_logger, log_kv
from src.prompts.code_generator_prompt import CodeGeneratorPromptBuilder
from src.schemas.core import CodeGeneratorOutput, GenerationRequest
from src.schemas.model import ModelRequest


class CodeGenerator:
    """Generate initial chart code using a configurable model client."""

    def __init__(
        self,
        model_client: ModelClient | None = None,
        prompt_builder: CodeGeneratorPromptBuilder | None = None,
        model_name: str | None = None,
        temperature: float | None = None,
        output_dir: str | Path = "output",
    ) -> None:
        """Initialize the module with injectable prompt and model dependencies."""
        self.logger = get_logger(__name__)
        self.prompt_builder = prompt_builder or CodeGeneratorPromptBuilder()
        self.output_dir = Path(output_dir)
        if model_client is None:
            config = load_code_generator_config()
            if config.provider != "openai_compatible":
                raise ValueError(
                    f"Unsupported CHARTCRAFT_MODEL_PROVIDER: {config.provider}"
                )
            self.model_client = OpenAICompatibleModelClient(
                api_key=config.api_key,
                base_url=config.base_url,
                timeout_seconds=config.timeout_seconds,
                default_headers=config.default_headers,
                max_retries=config.max_retries,
                retry_backoff_seconds=config.retry_backoff_seconds,
            )
            self.model_name = config.model_name
            self.temperature = config.temperature
        else:
            self.model_client = model_client
            self.model_name = model_name or "injected-model-client"
            self.temperature = 0.0 if temperature is None else temperature

    def run(self, request: GenerationRequest) -> CodeGeneratorOutput:
        """Generate initial chart code and parse it into the module schema."""
        source_image_path = self._resolve_image_path(request)
        image_data_url = self._build_image_data_url(source_image_path)
        messages = self.prompt_builder.build_messages(request, image_data_url)
        model_request = ModelRequest(
            model_name=self.model_name,
            messages=messages,
            temperature=self.temperature,
        )
        model_response = self.model_client.generate(model_request)
        result = self._parse_model_response(model_response.content)
        output_path = self._save_generated_code(
            generated_code=result.generated_code,
            source_png_name=request.source_png_name,
            experiment_name=request.experiment_name,
        )
        result = CodeGeneratorOutput(
            generated_code=result.generated_code,
            saved_code_path=str(output_path),
            source_image_path=str(source_image_path),
        )
        log_kv(
            self.logger,
            "code_generator_completed",
            user_goal=request.user_goal,
            model_name=model_response.model_name,
            dataset_name=request.dataset_name,
            source_png_name=request.source_png_name,
            output_path=str(output_path),
        )
        return result

    def _parse_model_response(self, content: str) -> CodeGeneratorOutput:
        """Parse and validate a model response into `CodeGeneratorOutput`."""
        cleaned_content = self._strip_markdown_fences(content)
        try:
            parsed = json.loads(cleaned_content)
        except json.JSONDecodeError as exc:
            raise ValueError("Code generator model response was not valid JSON") from exc

        generated_code = self._strip_markdown_fences(str(parsed.get("generated_code", "")))
        if not generated_code.strip():
            raise ValueError("Code generator model response did not include generated_code")

        return CodeGeneratorOutput(
            generated_code=generated_code.rstrip() + "\n",
            saved_code_path="",
            source_image_path="",
        )

    def _strip_markdown_fences(self, value: str) -> str:
        """Remove common markdown code fences from model output."""
        text = value.strip()
        if text.startswith("```") and text.endswith("```"):
            lines = text.splitlines()
            if len(lines) >= 2:
                return "\n".join(lines[1:-1]).strip()
        return text

    def _save_generated_code(
        self,
        generated_code: str,
        source_png_name: str,
        experiment_name: str,
    ) -> Path:
        """Persist generated Python code to the configured output directory."""
        safe_experiment_name = Path(experiment_name).name or "default_exp"
        safe_png_name = Path(source_png_name).name or "input_chart.png"
        png_stem = Path(safe_png_name).stem or "input_chart"
        output_subdir = self.output_dir / safe_experiment_name / png_stem
        output_subdir.mkdir(parents=True, exist_ok=True)
        output_path = output_subdir / f"direct_{png_stem}.py"
        output_path.write_text(generated_code, encoding="utf-8")
        return output_path

    def _build_image_data_url(self, image_path: Path) -> str:
        """Read the requested PNG and convert it to a data URL for multimodal APIs."""
        if image_path.suffix.lower() != ".png":
            raise ValueError(f"CodeGenerator only supports PNG input, got: {image_path}")

        image_bytes = image_path.read_bytes()
        encoded = base64.b64encode(image_bytes).decode("ascii")
        return f"data:image/png;base64,{encoded}"

    def _resolve_image_path(self, request: GenerationRequest) -> Path:
        """Resolve the requested PNG under the local `data/` directory."""
        safe_png_name = Path(request.source_png_name).name
        if not safe_png_name:
            raise ValueError("source_png_name must not be empty")

        data_root = Path("data").resolve()
        candidate = (data_root / request.dataset_name / safe_png_name).resolve()
        try:
            candidate.relative_to(data_root)
        except ValueError as exc:
            raise ValueError("Resolved PNG path must stay within the data directory") from exc

        if not candidate.exists():
            raise FileNotFoundError(f"PNG input not found: {candidate}")

        return candidate
