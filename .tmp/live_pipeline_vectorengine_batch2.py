"""Run two live VectorEngine-backed chart pipeline samples."""

from __future__ import annotations

import json
import os
import sys
import traceback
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
from src.schemas.core import CodeGeneratorOutput, GenerationRequest
from src.schemas.model import ImageContentPart, ModelRequest, ModelResponse, TextContentPart
from src.tools.tool_runner import ToolRunner
from src.verification.tool_output_verifier import ToolOutputVerifier


class OpenAISDKModelClient(ModelClient):
    """OpenAI SDK-backed client for VectorEngine live tests."""

    def __init__(self, api_key: str, base_url: str) -> None:
        """Initialize SDK client."""
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key, base_url=base_url, timeout=120.0)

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
                        parts.append({"type": "image_url", "image_url": {"url": part.image_url}})
                content = parts
            messages.append({"role": message.role, "content": content})
        response = self.client.chat.completions.create(
            model=model_request.model_name,
            messages=messages,
            temperature=model_request.temperature,
            response_format={"type": model_request.response_format},
        )
        return ModelResponse(
            model_name=model_request.model_name,
            content=response.choices[0].message.content or "",
            raw_response=response.model_dump_json(),
        )


def build_controller() -> PipelineController:
    """Build a controller wired to live VectorEngine model calls."""
    sdk_client = OpenAISDKModelClient(
        api_key=os.environ["VECTORENGINE_API_KEY"],
        base_url=os.environ["CHARTCRAFT_MODEL_BASE_URL"],
    )
    return PipelineController(
        code_generator=CodeGenerator(
            model_client=sdk_client,
            model_name=os.environ["CHARTCRAFT_MODEL_NAME"],
            temperature=0.0,
        ),
        code_runner=CodeRunner(),
        initial_triage=InitialTriage(
            model_client=sdk_client,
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


def summarize_result(request: GenerationRequest, result) -> dict:
    """Build a compact summary for one successful case."""
    repaired_code_path = Path(result.generator_output.saved_code_path).with_name("repair_round_1.py")
    repaired_code_path.write_text(result.repair_result.new_code, encoding="utf-8")
    repaired_execution = CodeRunner().run(
        CodeGeneratorOutput(
            generated_code=result.repair_result.new_code,
            saved_code_path=str(repaired_code_path),
            source_image_path=result.generator_output.source_image_path,
        )
    )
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
    return {
        "case": request.source_png_name,
        "status": "ok",
        "source_image_path": result.generator_output.source_image_path,
        "generated_code_path": result.generator_output.saved_code_path,
        "initial_rendered_image_path": result.execution_result.rendered_image_path,
        "initial_comparison_image_path": result.execution_result.comparison_image_path,
        "triage": {
            "route": result.triage_result.route,
            "suspected_failure_mode": result.triage_result.suspected_failure_mode,
            "reason": result.triage_result.reason,
            "evidence_goal_count": len(result.triage_result.evidence_goals),
        },
        "evidence": {
            "artifact_path": result.evidence_result.evidence_artifact_path,
            "item_count": len(result.evidence_result.evidence_items),
            "execution_stats": result.evidence_result.execution_stats,
        },
        "judge": {
            "verdict": result.visual_judge_result.verdict,
            "should_repair": result.visual_judge_result.should_repair,
            "reasoning": result.visual_judge_result.reasoning,
            "repair_targets": result.visual_judge_result.repair_targets,
            "failed_dimensions": failed_dimensions,
        },
        "repair": {
            "proposal": result.repair_result.repair_proposal.change_summary,
            "repaired_code_path": str(repaired_code_path),
            "repaired_rendered_image_path": repaired_execution.rendered_image_path,
            "repaired_comparison_image_path": repaired_execution.comparison_image_path,
            "repaired_execution_success": repaired_execution.success,
            "new_code_preview": result.repair_result.new_code[:800],
        },
    }


def main() -> int:
    """Run the selected cases and print JSON summaries."""
    os.environ.setdefault("CHARTCRAFT_AGENTS_PARENT_DIR", r"D:\WORK\agent")
    cases = ["area_1.png", "bar_1.png"]
    summaries = []
    for image_name in cases:
        request = GenerationRequest(
            chart_spec="Recreate the reference chart faithfully from the image.",
            user_goal="Generate a visually faithful Python/matplotlib reproduction.",
            dataset_name="direct_600",
            source_png_name=image_name,
            experiment_name="vectorengine_live_batch2",
        )
        try:
            controller = build_controller()
            result = controller.run(request)
            summaries.append(summarize_result(request, result))
        except Exception as exc:
            summaries.append(
                {
                    "case": image_name,
                    "status": "error",
                    "error": str(exc),
                    "traceback_tail": traceback.format_exc().splitlines()[-12:],
                }
            )
    print(json.dumps({"results": summaries}, ensure_ascii=False, indent=2))
    return 0 if all(item["status"] == "ok" for item in summaries) else 1


if __name__ == "__main__":
    raise SystemExit(main())
