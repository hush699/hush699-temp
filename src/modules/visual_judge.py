"""Visual judge module backed by an optional multimodal judge agent."""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any

from src.execution.logging_utils import get_logger, log_kv
from src.execution.pipeline_artifact_io import (
    resolve_pipeline_artifact_path,
    save_json_artifact,
)
from src.schemas.core import VisualJudgeRequest, VisualJudgeResult


class VisualJudge:
    """Evaluate generated charts with a multimodal judge when configured."""

    def __init__(
        self,
        judge_agent: Any | None = None,
        model_name: str | None = None,
        agents_parent_dir: str | Path | None = None,
        enable_model: bool | None = None,
        **agent_config: Any,
    ) -> None:
        """Initialize the visual judge with an injectable external agent."""
        self.logger = get_logger(__name__)
        self.judge_agent = judge_agent
        self.model_name = model_name
        # Keep parameter for backward compatibility, but vendored agents are
        # now resolved from the local repository package.
        self.agents_parent_dir = Path(agents_parent_dir) if agents_parent_dir else None
        self.agent_config = dict(agent_config)
        self.enable_model = (
            self._read_bool_env("CHARTCRAFT_ENABLE_MM_JUDGE")
            if enable_model is None
            else enable_model
        )
        if self.judge_agent is None and self.enable_model:
            self.judge_agent = self._load_default_judge_agent()

    def run(self, request: VisualJudgeRequest) -> VisualJudgeResult:
        """Judge the current generated chart and return repair targets."""
        objective_evidence_json = self._build_objective_evidence_json(request)
        self._save_visual_judge_input(request, objective_evidence_json)
        if self.judge_agent is None:
            return self._fallback_result(request)

        _, _, raw_response, normalized = self.judge_agent.act(
            request.generator_output.source_image_path,
            request.execution_result.rendered_image_path,
            objective_evidence_json=objective_evidence_json,
        )
        verdict = str(normalized.get("overall_decision", "accept")).strip() or "accept"
        reasoning = (
            str(normalized.get("global_summary", "")).strip()
            or "Visual judge completed without a summary."
        )
        repair_targets = normalized.get("repair_targets", [])
        if not isinstance(repair_targets, list):
            repair_targets = []
        if repair_targets:
            verdict = "reject"
            normalized["overall_decision"] = "reject"
            normalized["decision_source"] = "repair_targets_override"
        result = VisualJudgeResult(
            verdict=verdict,
            reasoning=reasoning,
            should_repair=bool(repair_targets) or verdict == "reject",
            diagnosis=normalized,
            repair_targets=repair_targets,
            raw_response=raw_response,
        )
        log_kv(
            self.logger,
            "visual_judge_completed",
            verdict=result.verdict,
            should_repair=result.should_repair,
            repair_target_count=len(result.repair_targets),
            judge_mode="model",
        )
        return result

    def _save_visual_judge_input(
        self,
        request: VisualJudgeRequest,
        objective_evidence_json: dict[str, Any],
    ) -> None:
        """Persist the exact compact evidence package sent to VisualJudge."""
        artifact_path = resolve_pipeline_artifact_path(
            request.generator_output.saved_code_path,
            "visual_judge_input",
        )
        save_json_artifact(
            artifact_path,
            {
                "reference_image_path": request.generator_output.source_image_path,
                "generated_image_path": request.execution_result.rendered_image_path,
                "comparison_image_path": request.execution_result.comparison_image_path,
                "triage": request.triage_result,
                "objective_evidence_json": objective_evidence_json,
            },
        )
        log_kv(
            self.logger,
            "visual_judge_input_saved",
            artifact_path=str(artifact_path),
        )

    def _load_default_judge_agent(self) -> Any:
        """Load vendored `agents.MMJudgeAgent` from the local repository."""
        from agents.MMJudgeAgent import MMJudgeAgent

        model_name = (
            self.model_name
            or os.getenv("CHARTCRAFT_JUDGE_MODEL_NAME")
            or os.getenv("CHARTCRAFT_MODEL_NAME")
        )
        if not model_name:
            raise ValueError(
                "Missing judge model name. Set CHARTCRAFT_JUDGE_MODEL_NAME or CHARTCRAFT_MODEL_NAME."
            )
        return MMJudgeAgent(model_name, **self.agent_config)

    def _build_objective_evidence_json(self, request: VisualJudgeRequest) -> dict[str, Any]:
        """Build compact objective evidence passed to the external judge."""
        artifact_path = request.evidence_result.evidence_artifact_path
        if artifact_path and Path(artifact_path).exists():
            try:
                return json.loads(Path(artifact_path).read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                log_kv(
                    self.logger,
                    "visual_judge_evidence_artifact_parse_failed",
                    artifact_path=artifact_path,
                )

        return {
            "triage": asdict(request.triage_result),
            "evidence_items": [asdict(item) for item in request.evidence_result.evidence_items],
            "evidence_records": [
                asdict(record) for record in request.evidence_result.evidence_records
            ],
            "execution_stats": dict(request.evidence_result.execution_stats),
        }

    def _fallback_result(self, request: VisualJudgeRequest) -> VisualJudgeResult:
        """Return a deterministic fallback when model judging is disabled."""
        reasoning = (
            f"Triage issue: {request.triage_result.issue_summary} "
            f"| evidence items: {len(request.evidence_result.evidence_items)}"
        )
        result = VisualJudgeResult(
            verdict="reject",
            reasoning=reasoning,
            should_repair=True,
            diagnosis={
                "overall_decision": "reject",
                "global_summary": reasoning,
                "repair_targets": [],
                "dimensions": {},
                "judge_mode": "fallback",
            },
            repair_targets=[],
        )
        log_kv(self.logger, "visual_judge_completed", verdict=result.verdict, judge_mode="fallback")
        return result

    def _read_bool_env(self, name: str) -> bool:
        """Read a boolean feature flag from environment variables."""
        raw_value = os.getenv(name, "0").strip().lower()
        return raw_value in {"1", "true", "yes", "on"}
