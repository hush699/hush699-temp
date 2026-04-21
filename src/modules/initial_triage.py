"""Initial triage module with model-backed routing decisions."""

from __future__ import annotations

import base64
import json
from pathlib import Path

from src.execution.config import load_code_generator_config
from src.execution.model_client import ModelClient, OpenAICompatibleModelClient
from src.execution.logging_utils import get_logger, log_kv
from src.prompts.initial_triage_prompt import InitialTriagePromptBuilder
from src.schemas.core import (
    CodeExecutionResult,
    CodeGeneratorOutput,
    InitialTriageResult,
    TriageEvidenceGoal,
    TriageRequest,
)
from src.schemas.model import ModelRequest


class InitialTriage:
    """Produce a structured triage routing decision from comparison images."""

    def __init__(
        self,
        model_client: ModelClient | None = None,
        prompt_builder: InitialTriagePromptBuilder | None = None,
        model_name: str | None = None,
        temperature: float = 0.0,
    ) -> None:
        """Initialize the module."""
        self.logger = get_logger(__name__)
        self.prompt_builder = prompt_builder or InitialTriagePromptBuilder()
        self.temperature = temperature
        self.model_name = model_name or ""
        self.model_client = model_client
        self._enabled = True

        if self.model_client is None:
            try:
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
                )
                self.model_name = self.model_name or config.model_name
                self.temperature = config.temperature
            except Exception as exc:
                self._enabled = False
                log_kv(self.logger, "initial_triage_model_disabled", reason=str(exc))

    def run(
        self,
        generator_output: CodeGeneratorOutput,
        execution_result: CodeExecutionResult,
    ) -> InitialTriageResult:
        """Run triage via model; fallback to a deterministic route if unavailable."""
        if not execution_result.success:
            return self._fallback_result(
                suspected_failure_mode="execution_failure",
                reason="Generated chart code failed to render.",
                route="tool_assisted",
            )

        if not self._enabled or self.model_client is None:
            return self._fallback_result(
                suspected_failure_mode="unknown_visual_gap",
                reason="Triage model unavailable; fallback to judge_only.",
                route="judge_only",
            )

        request = TriageRequest(
            task_id=Path(generator_output.saved_code_path).stem,
            comparison_image_path=execution_result.comparison_image_path,
            execution_summary=self._build_execution_summary(execution_result),
        )
        image_data_url = self._to_png_data_url(request.comparison_image_path)
        messages = self.prompt_builder.build_messages(request, image_data_url)
        model_request = ModelRequest(
            model_name=self.model_name,
            messages=messages,
            temperature=self.temperature,
        )
        model_response = self.model_client.generate(model_request)
        result = self._parse_model_response(model_response.content)

        log_kv(
            self.logger,
            "initial_triage_completed",
            code_length=len(generator_output.generated_code),
            execution_success=execution_result.success,
            route=result.route,
        )
        return result

    def _build_execution_summary(self, execution_result: CodeExecutionResult) -> str:
        """Build a compact execution summary string for triage context."""
        stderr = execution_result.stderr.strip()
        stderr_part = stderr[:400] if stderr else "none"
        return (
            f"success={execution_result.success}; return_code={execution_result.return_code}; "
            f"rendered_image_path={execution_result.rendered_image_path}; "
            f"comparison_image_path={execution_result.comparison_image_path}; "
            f"stderr={stderr_part}"
        )

    def _to_png_data_url(self, image_path: str) -> str:
        """Read a PNG file and return a data URL string."""
        path = Path(image_path)
        image_bytes = path.read_bytes()
        encoded = base64.b64encode(image_bytes).decode("ascii")
        return f"data:image/png;base64,{encoded}"

    def _parse_model_response(self, content: str) -> InitialTriageResult:
        """Parse model JSON output into `InitialTriageResult`."""
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError("InitialTriage model response was not valid JSON") from exc

        route = str(payload.get("route", "judge_only")).strip() or "judge_only"
        suspected = str(payload.get("suspected_failure_type", "unknown")).strip() or "unknown"
        reason = str(payload.get("reason", "")).strip() or "No reason provided."
        image_mode = str(payload.get("image_mode", "unknown")).strip() or "unknown"
        goals_payload = payload.get("evidence_goals", [])
        evidence_goals: list[TriageEvidenceGoal] = []
        if isinstance(goals_payload, list):
            for index, item in enumerate(goals_payload, start=1):
                if not isinstance(item, dict):
                    continue
                evidence_goals.append(
                    TriageEvidenceGoal(
                        target_ref=str(item.get("target_ref", "global")).strip() or "global",
                        evidence_type=str(item.get("evidence_type", "Series/Object Evidence")).strip()
                        or "Series/Object Evidence",
                        reason=str(item.get("reason", "triage requested additional evidence")).strip()
                        or "triage requested additional evidence",
                        priority=int(item.get("priority", index)),
                    )
                )

        evidence_goals.sort(key=lambda goal: goal.priority)
        evidence_goal = (
            evidence_goals[0].reason
            if evidence_goals
            else "No additional evidence requested; proceed to visual judging."
        )
        issue_summary = reason

        return InitialTriageResult(
            route=route,
            reason=reason,
            issue_summary=issue_summary,
            evidence_goal=evidence_goal,
            suspected_failure_mode=suspected,
            image_mode=image_mode,
            evidence_goals=evidence_goals,
        )

    def _fallback_result(
        self,
        suspected_failure_mode: str,
        reason: str,
        route: str,
    ) -> InitialTriageResult:
        """Return a deterministic fallback result when model triage is unavailable."""
        return InitialTriageResult(
            route=route,
            reason=reason,
            issue_summary=reason,
            evidence_goal=(
                "Request targeted evidence for rendering failure."
                if route == "tool_assisted"
                else "No additional evidence requested; proceed to visual judging."
            ),
            suspected_failure_mode=suspected_failure_mode,
            image_mode="unknown",
            evidence_goals=[],
        )
