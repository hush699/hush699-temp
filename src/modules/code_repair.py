"""Code repair module backed by an optional revision agent."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from src.execution.logging_utils import get_logger, log_kv
from src.schemas.core import CodeRepairRequest, CodeRepairResult, RepairProposal


class CodeRepair:
    """Produce repaired chart code from visual judge diagnosis."""

    def __init__(
        self,
        repair_agent: Any | None = None,
        model_name: str | None = None,
        agents_parent_dir: str | Path | None = None,
        enable_model: bool | None = None,
        **agent_config: Any,
    ) -> None:
        """Initialize the repair module with an injectable revision agent."""
        self.logger = get_logger(__name__)
        self.repair_agent = repair_agent
        self.model_name = model_name
        self.agents_parent_dir = Path(
            agents_parent_dir
            or os.getenv("CHARTCRAFT_AGENTS_PARENT_DIR", r"D:\WORK\agent")
        )
        self.agent_config = dict(agent_config)
        self.enable_model = (
            self._read_bool_env("CHARTCRAFT_ENABLE_CODE_REPAIR_MODEL")
            if enable_model is None
            else enable_model
        )
        if self.repair_agent is None and self.enable_model:
            self.repair_agent = self._load_default_repair_agent()

    def run(self, request: CodeRepairRequest) -> CodeRepairResult:
        """Generate repaired code from the judge result."""
        proposal = self._build_repair_proposal(request)
        if self.repair_agent is None or not request.visual_judge_result.should_repair:
            result = CodeRepairResult(
                repair_proposal=proposal,
                new_code=self._fallback_code(request),
            )
            log_kv(
                self.logger,
                "code_repair_completed",
                repair_mode="fallback",
                new_code_length=len(result.new_code),
            )
            return result

        execution_status = "success" if request.execution_result.success else "failed"
        traceback_or_none = request.execution_result.stderr.strip() or "None"
        prompt, system_prompt = self.repair_agent.revision_prompt_assembler(
            request.generator_output.generated_code,
            judge_json=request.visual_judge_result.diagnosis,
            execution_status=execution_status,
            traceback_or_none=traceback_or_none,
        )
        raw_response = self.repair_agent.t2t_generate(
            prompt,
            system_prompt=system_prompt,
            temperature=self.agent_config.get("repair_temperature"),
        )
        repaired_code = self._extract_repaired_code(raw_response)
        result = CodeRepairResult(
            repair_proposal=proposal,
            new_code=repaired_code,
            raw_response=raw_response,
            prompt=prompt,
        )
        log_kv(
            self.logger,
            "code_repair_completed",
            repair_mode="model",
            repair_target_count=len(request.visual_judge_result.repair_targets),
            new_code_length=len(result.new_code),
        )
        return result

    def _load_default_repair_agent(self) -> Any:
        """Load `agents.RevisionAgent` from the configured external agents root."""
        if str(self.agents_parent_dir) not in sys.path:
            sys.path.insert(0, str(self.agents_parent_dir))
        from agents.RevisionAgent import RevisionAgent

        model_name = (
            self.model_name
            or os.getenv("CHARTCRAFT_REPAIR_MODEL_NAME")
            or os.getenv("CHARTCRAFT_MODEL_NAME")
        )
        if not model_name:
            raise ValueError(
                "Missing repair model name. Set CHARTCRAFT_REPAIR_MODEL_NAME or CHARTCRAFT_MODEL_NAME."
            )
        return RevisionAgent(model_name, **self.agent_config)

    def _build_repair_proposal(self, request: CodeRepairRequest) -> RepairProposal:
        """Build a structured repair proposal from judge targets."""
        targets = request.visual_judge_result.repair_targets
        if targets:
            target_text = "; ".join(
                str(item.get("instruction", item)) for item in targets if isinstance(item, dict)
            )
            if not target_text:
                target_text = "; ".join(str(item) for item in targets)
        else:
            target_text = "Apply the visual judge diagnosis to repair the chart."
        return RepairProposal(
            change_summary=target_text,
            rationale=request.visual_judge_result.reasoning,
        )

    def _fallback_code(self, request: CodeRepairRequest) -> str:
        """Return unchanged code when model repair is disabled or unnecessary."""
        return request.generator_output.generated_code.rstrip() + "\n"

    def _extract_repaired_code(self, raw_response: str) -> str:
        """Extract full Python source from fenced or plain model output."""
        text = (raw_response or "").strip()
        if "```python" in text:
            text = text.split("```python", 1)[1].split("```", 1)[0].strip()
        elif "```" in text:
            text = text.split("```", 1)[1].split("```", 1)[0].strip()
        if not text:
            raise ValueError("Repair model response did not include code")
        lines = [line for line in text.splitlines() if "TODO" not in line]
        return "\n".join(lines).rstrip() + "\n"

    def _read_bool_env(self, name: str) -> bool:
        """Read a boolean feature flag from environment variables."""
        raw_value = os.getenv(name, "0").strip().lower()
        return raw_value in {"1", "true", "yes", "on"}
