"""Initial triage module stub."""

from __future__ import annotations

from src.execution.logging_utils import get_logger, log_kv
from src.schemas.core import CodeExecutionResult, CodeGeneratorOutput, InitialTriageResult


class InitialTriage:
    """Produce a structured issue summary without bbox output."""

    def __init__(self) -> None:
        """Initialize the module."""
        self.logger = get_logger(__name__)

    def run(
        self,
        generator_output: CodeGeneratorOutput,
        execution_result: CodeExecutionResult,
    ) -> InitialTriageResult:
        """Return a deterministic triage result for the generated code."""
        result = InitialTriageResult(
            issue_summary=(
                "Mock issue detected in generated chart code."
                if execution_result.success
                else "Generated chart code did not render successfully."
            ),
            evidence_goal="Confirm whether the chart output matches the requested goal.",
            suspected_failure_mode=(
                "semantic_mismatch" if execution_result.success else "execution_failure"
            ),
        )
        log_kv(
            self.logger,
            "initial_triage_completed",
            code_length=len(generator_output.generated_code),
            execution_success=execution_result.success,
        )
        return result
