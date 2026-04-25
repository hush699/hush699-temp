"""Run one live VectorEngine-backed pipeline sample and print stage summaries."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.execution.code_runner import CodeRunner
from src.execution.model_client import ModelClient
from src.memory.evidence_memory import EvidenceMemory
from src.memory.repair_memory import RepairMemory
from src.modules.code_generator import CodeGenerator
from src.modules.code_repair import CodeRepair
from src.modules.evidence_agent import EvidenceAgent
from src.modules.initial_triage import InitialTriage
from src.modules.post_repair_judge import PostRepairJudge
from src.modules.visual_judge import VisualJudge
from src.pipeline.controller import PipelineController
from src.schemas.core import GenerationRequest
from src.schemas.model import ImageContentPart, ModelRequest, ModelResponse, TextContentPart
from src.tools.tool_runner import ToolRunner
from src.verification.tool_output_verifier import ToolOutputVerifier


class OpenAISDKModelClient(ModelClient):
    """OpenAI SDK-backed client for live VectorEngine testing."""

    def __init__(self, api_key: str, base_url: str) -> None:
        """Initialize SDK client."""
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key, base_url=base_url)

    def generate(self, model_request: ModelRequest) -> ModelResponse:
        """Execute a chat completion using the OpenAI SDK."""
        messages = []
        for message in model_request.messages:
            content = message.content
            if not isinstance(content, str):
                parts = []
                for part in content:
                    if isinstance(part, TextContentPart):
                        parts.append({"type": "text", "text": part.text})
                    elif isinstance(part, ImageContentPart):
                        parts.append(
                            {
                                "type": "image_url",
                                "image_url": {"url": part.image_url},
                            }
                        )
                content = parts
            messages.append({"role": message.role, "content": content})
        response = self.client.chat.completions.create(
            model=model_request.model_name,
            messages=messages,
            temperature=model_request.temperature,
            response_format={"type": model_request.response_format},
        )
        content = response.choices[0].message.content or ""
        return ModelResponse(
            model_name=model_request.model_name,
            content=content,
            raw_response=response.model_dump_json(),
        )


def main() -> int:
    """Run one case through the integrated pipeline."""
    os.environ.setdefault("CHARTCRAFT_AGENTS_PARENT_DIR", r"D:\WORK\agent")
    request = GenerationRequest(
        chart_spec="Recreate the reference chart faithfully from the image.",
        user_goal="Generate a visually faithful Python/matplotlib reproduction.",
        dataset_name="direct_600",
        source_png_name="3d_1.png",
        experiment_name="vectorengine_live_smoke",
    )
    controller = PipelineController(
        code_generator=CodeGenerator(
            model_client=OpenAISDKModelClient(
                api_key=os.environ["VECTORENGINE_API_KEY"],
                base_url=os.environ["CHARTCRAFT_MODEL_BASE_URL"],
            ),
            model_name=os.environ["CHARTCRAFT_MODEL_NAME"],
            temperature=0.0,
        ),
        code_runner=CodeRunner(),
        initial_triage=InitialTriage(
            model_client=OpenAISDKModelClient(
                api_key=os.environ["VECTORENGINE_API_KEY"],
                base_url=os.environ["CHARTCRAFT_MODEL_BASE_URL"],
            ),
            model_name=os.environ["CHARTCRAFT_MODEL_NAME"],
            temperature=0.0,
        ),
        tool_runner=ToolRunner(),
        tool_output_verifier=ToolOutputVerifier(),
        evidence_agent=EvidenceAgent(),
        visual_judge=VisualJudge(
            enable_model=True,
            model_name=os.environ["CHARTCRAFT_JUDGE_MODEL_NAME"],
            api_base=os.environ["CHARTCRAFT_MODEL_BASE_URL"],
            api_key_env="VECTORENGINE_API_KEY",
            judge_temperature=0.0,
            max_repair_targets_per_round=2,
        ),
        code_repair=CodeRepair(
            enable_model=True,
            model_name=os.environ["CHARTCRAFT_REPAIR_MODEL_NAME"],
            api_base=os.environ["CHARTCRAFT_MODEL_BASE_URL"],
            api_key_env="VECTORENGINE_API_KEY",
            repair_temperature=0.0,
        ),
        post_repair_judge=PostRepairJudge(),
        evidence_memory=EvidenceMemory(),
        repair_memory=RepairMemory(),
    )
    result = controller.run(request)

    repaired_code_path = Path(result.generator_output.saved_code_path).with_name(
        "repair_round_1.py"
    )
    repaired_code_path.write_text(result.repair_result.new_code, encoding="utf-8")

    diagnosis = result.visual_judge_result.diagnosis
    dimensions = diagnosis.get("dimensions", {}) if isinstance(diagnosis, dict) else {}
    failed_dimensions = {
        name: {
            "severity": entry.get("severity"),
            "reason": entry.get("reason"),
            "suggestion": entry.get("suggestion"),
        }
        for name, entry in dimensions.items()
        if isinstance(entry, dict) and entry.get("severity", 0)
    }
    summary = {
        "request": {
            "dataset_name": request.dataset_name,
            "source_png_name": request.source_png_name,
            "experiment_name": request.experiment_name,
        },
        "code_generator": {
            "saved_code_path": result.generator_output.saved_code_path,
            "source_image_path": result.generator_output.source_image_path,
            "generated_code_preview": result.generator_output.generated_code[:700],
        },
        "code_runner": {
            "success": result.execution_result.success,
            "rendered_image_path": result.execution_result.rendered_image_path,
            "comparison_image_path": result.execution_result.comparison_image_path,
            "return_code": result.execution_result.return_code,
            "stderr_preview": result.execution_result.stderr[:700],
        },
        "initial_triage": {
            "route": result.triage_result.route,
            "suspected_failure_mode": result.triage_result.suspected_failure_mode,
            "reason": result.triage_result.reason,
            "evidence_goals": [
                {
                    "target_ref": goal.target_ref,
                    "evidence_type": goal.evidence_type,
                    "reason": goal.reason,
                    "priority": goal.priority,
                }
                for goal in result.triage_result.evidence_goals
            ],
        },
        "evidence_agent": {
            "evidence_artifact_path": result.evidence_result.evidence_artifact_path,
            "evidence_items": [
                {"summary": item.summary, "source": item.source}
                for item in result.evidence_result.evidence_items
            ],
            "execution_stats": result.evidence_result.execution_stats,
        },
        "visual_judge": {
            "verdict": result.visual_judge_result.verdict,
            "should_repair": result.visual_judge_result.should_repair,
            "reasoning": result.visual_judge_result.reasoning,
            "repair_targets": result.visual_judge_result.repair_targets,
            "failed_dimensions": failed_dimensions,
            "raw_response_preview": result.visual_judge_result.raw_response[:1000],
        },
        "code_repair": {
            "repair_proposal": {
                "change_summary": result.repair_result.repair_proposal.change_summary,
                "rationale": result.repair_result.repair_proposal.rationale,
            },
            "repaired_code_path": str(repaired_code_path),
            "new_code_preview": result.repair_result.new_code[:1200],
            "raw_response_preview": result.repair_result.raw_response[:1000],
        },
        "post_repair_judge": {
            "verdict": result.post_repair_result.verdict,
            "passed": result.post_repair_result.passed,
            "reasoning": result.post_repair_result.reasoning,
        },
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
