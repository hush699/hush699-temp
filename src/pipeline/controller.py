"""Pipeline controller that owns module execution order."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from src.execution.code_runner import CodeRunner
from src.execution.logging_utils import get_logger, log_kv
from src.execution.pipeline_artifact_io import (
    resolve_pipeline_artifact_path,
    save_json_artifact,
)
from src.execution.triage_artifact_io import (
    resolve_triage_output_path,
    save_triage_result,
)
from src.memory.evidence_memory import EvidenceMemory
from src.memory.repair_memory import RepairMemory
from src.modules.code_generator import CodeGenerator
from src.modules.code_repair import CodeRepair
from src.modules.evidence_agent import EvidenceAgent
from src.modules.initial_triage import InitialTriage
from src.modules.post_repair_judge import PostRepairJudge
from src.modules.visual_judge import VisualJudge
from src.schemas.core import (
    CodeExecutionResult,
    CodeGeneratorOutput,
    CodeRepairResult,
    CodeRepairRequest,
    EvidenceAgentRequest,
    GenerationRequest,
    ImageContext,
    EvidenceAgentResult,
    PipelineRunResult,
    PlanningConstraints,
    VisualJudgeResult,
    VisualJudgeRequest,
)
from src.tools.tool_runner import ToolRunner
from src.verification.tool_output_verifier import ToolOutputVerifier


class PipelineController:
    """Own the fixed module sequencing for the chart repair pipeline."""

    def __init__(
        self,
        code_generator: CodeGenerator,
        code_runner: CodeRunner,
        initial_triage: InitialTriage,
        tool_runner: ToolRunner,
        tool_output_verifier: ToolOutputVerifier,
        evidence_agent: EvidenceAgent,
        visual_judge: VisualJudge,
        code_repair: CodeRepair,
        post_repair_judge: PostRepairJudge,
        evidence_memory: EvidenceMemory,
        repair_memory: RepairMemory,
    ) -> None:
        """Initialize the controller with explicit module dependencies."""
        self.code_generator = code_generator
        self.code_runner = code_runner
        self.initial_triage = initial_triage
        self.tool_runner = tool_runner
        self.tool_output_verifier = tool_output_verifier
        self.evidence_agent = evidence_agent
        self.visual_judge = visual_judge
        self.code_repair = code_repair
        self.post_repair_judge = post_repair_judge
        self.evidence_memory = evidence_memory
        self.repair_memory = repair_memory
        self.logger = get_logger(__name__)
        self.evidence_agent.configure_execution_runtime(
            tool_runner=self.tool_runner,
            tool_output_verifier=self.tool_output_verifier,
        )

    def run(self, request: GenerationRequest) -> PipelineRunResult:
        """Execute the smallest working version of the fixed pipeline."""
        log_kv(self.logger, "pipeline_started", user_goal=request.user_goal)
        generator_output = self.code_generator.run(request)
        execution_result = self.code_runner.run(generator_output)
        triage_result = self.initial_triage.run(generator_output, execution_result)
        triage_output_path = resolve_triage_output_path(generator_output.saved_code_path)
        save_triage_result(triage_output_path, triage_result)
        case_dir = Path(generator_output.saved_code_path).parent
        code_stem = Path(generator_output.saved_code_path).stem
        png_stem = code_stem[len("direct_") :] if code_stem.startswith("direct_") else code_stem
        tool_gt_image_path = generator_output.source_image_path
        if triage_result.route == "tool_assisted":
            tool_gt_image_path = self._resolve_tool_gt_image_path(
                request,
                generator_output.source_image_path,
            )
        evidence_result = self.evidence_agent.run(
            EvidenceAgentRequest(
                evidence_goal=triage_result.evidence_goal,
                triage_route=triage_result.route,
                triage_reason=triage_result.reason,
                issue_summary=triage_result.issue_summary,
                case_dir=str(case_dir),
                png_stem=png_stem,
                triage_artifact_path=str(triage_output_path),
                triage_evidence_goals=triage_result.evidence_goals,
                gt_image_path=tool_gt_image_path,
                generated_image_path=execution_result.rendered_image_path,
                max_rounds=1,
                round_index=1,
                available_tools=["nemotron_bbox_ocr_tool", "segment_from_bbox", "axis_confirm_tool", "axis_tool" ,"color_tool", "ocr_from_bboxes_tool" ,"verify_tool" ,"tool_registry" ,"tool_runner"],
                image_context=ImageContext(
                    gt_image_path=tool_gt_image_path,
                    generated_image_path=execution_result.rendered_image_path,
                    comparison_image_path=execution_result.comparison_image_path,
                ),
                planning_constraints=PlanningConstraints(
                    max_steps=40,
                    max_attempts_per_step=3,
                    allow_segmentation=True,
                ),
            )
        )
        self.evidence_memory.add_items(evidence_result.evidence_items)
        visual_judge_result = self.visual_judge.run(
            VisualJudgeRequest(
                generator_output=generator_output,
                execution_result=execution_result,
                triage_result=triage_result,
                evidence_result=evidence_result,
            )
        )
        visual_judge_result = self._merge_verified_evidence_for_repair(
            visual_judge_result=visual_judge_result,
            evidence_result=evidence_result,
        )
        code_repair_request = CodeRepairRequest(
            generator_output=generator_output,
            execution_result=execution_result,
            visual_judge_result=visual_judge_result,
        )
        code_repair_input_path = self._save_code_repair_input(code_repair_request)
        repair_result = self.code_repair.run(code_repair_request)
        self.repair_memory.add_proposal(repair_result.repair_proposal)
        repaired_execution_result = self._run_repaired_code(
            generator_output=generator_output,
            repair_result=repair_result,
            png_stem=png_stem,
        )
        post_repair_result = self.post_repair_judge.run(repair_result)
        log_kv(
            self.logger,
            "pipeline_completed",
            post_repair_passed=post_repair_result.passed,
            triage_output_path=str(triage_output_path),
            code_repair_input_path=str(code_repair_input_path),
            repaired_rendered_image_path=(
                repaired_execution_result.rendered_image_path
                if repaired_execution_result is not None
                else ""
            ),
        )
        return PipelineRunResult(
            generator_output=generator_output,
            execution_result=execution_result,
            triage_result=triage_result,
            evidence_result=evidence_result,
            visual_judge_result=visual_judge_result,
            repair_result=repair_result,
            repaired_execution_result=repaired_execution_result,
            post_repair_result=post_repair_result,
        )

    def _resolve_tool_gt_image_path(
        self,
        request: GenerationRequest,
        fallback_path: str,
    ) -> str:
        """Resolve tool GT input by preferring direct datasets over customized datasets."""
        source_png_name = Path(request.source_png_name).name
        candidates = []
        if request.dataset_name.startswith("customized_"):
            suffix = request.dataset_name[len("customized_") :]
            candidates.append(Path("data") / f"direct_{suffix}" / source_png_name)
        candidates.append(Path("data") / "direct_1800" / source_png_name)
        for candidate in candidates:
            if candidate.exists():
                return str(candidate)
        return fallback_path

    def _merge_verified_evidence_for_repair(
        self,
        visual_judge_result: VisualJudgeResult,
        evidence_result: EvidenceAgentResult,
    ) -> VisualJudgeResult:
        """Inject deterministic verified evidence into repair targets before repair."""
        color_evidence = self._extract_verified_color_evidence(evidence_result)
        if not color_evidence:
            return visual_judge_result

        merged = copy.deepcopy(visual_judge_result)
        color_instruction = self._build_verified_color_instruction(color_evidence)
        updated_targets = []
        changed = False
        for target in merged.repair_targets:
            if not isinstance(target, dict):
                updated_targets.append(target)
                continue
            updated_target = dict(target)
            if str(updated_target.get("dimension", "")).strip() == "color_consistency":
                updated_target["instruction"] = color_instruction
                updated_target["use_verified_color_evidence"] = True
                updated_target["verified_color_evidence"] = list(color_evidence)
                changed = True
            updated_targets.append(updated_target)
        if changed:
            merged.repair_targets = updated_targets
            self._update_color_diagnosis_with_verified_evidence(
                merged.diagnosis,
                color_instruction,
                color_evidence,
            )
            log_kv(
                self.logger,
                "verified_color_evidence_merged",
                color_evidence_count=len(color_evidence),
            )
        return merged

    def _extract_verified_color_evidence(
        self,
        evidence_result: EvidenceAgentResult,
    ) -> list[dict[str, str]]:
        """Extract selected HEX values from verified per-step color attempts."""
        recipe_targets = self._build_recipe_index_target_map(evidence_result)
        color_by_series: dict[str, str] = {}
        series_order: list[str] = []
        for attempt in evidence_result.step_attempts:
            if not attempt.accepted:
                continue
            if attempt.tool_name != "color_tool":
                continue
            if attempt.verifier_note != "verified_color_payload":
                continue
            selected_hex = self._extract_selected_hex(attempt.payload)
            if not selected_hex:
                continue
            recipe_index = self._extract_recipe_index(attempt.step_id)
            target_ref = recipe_targets.get(recipe_index, "")
            series_name = self._extract_series_name_from_target(target_ref)
            if series_name not in color_by_series:
                series_order.append(series_name)
            color_by_series[series_name] = selected_hex
        return [
            {"series": series_name, "selected_hex": color_by_series[series_name]}
            for series_name in series_order
        ]

    def _build_recipe_index_target_map(
        self,
        evidence_result: EvidenceAgentResult,
    ) -> dict[int, str]:
        """Map one-based recipe indexes to their original target references."""
        if evidence_result.evidence_plan is None:
            return {}
        return {
            index: recipe.target_ref or recipe.goal
            for index, recipe in enumerate(evidence_result.evidence_plan.recipes, start=1)
        }

    def _extract_recipe_index(self, step_id: str) -> int:
        """Extract the one-based recipe index from a planned step id."""
        match = re.match(r"recipe_(\d+)_", step_id)
        if not match:
            return 0
        return int(match.group(1))

    def _extract_series_name_from_target(self, target_ref: str) -> str:
        """Extract a readable series/category name from a recipe target reference."""
        quoted = re.search(r"'([^']+)'", target_ref)
        if quoted:
            return quoted.group(1).strip()
        normalized = target_ref.strip()
        if normalized:
            return normalized
        return "unknown_series"

    def _extract_selected_hex(self, payload: Any) -> str:
        """Extract and normalize selected_hex from a color tool payload."""
        parsed = payload
        if isinstance(parsed, str):
            try:
                parsed = json.loads(parsed)
            except json.JSONDecodeError:
                return ""
        if not isinstance(parsed, dict):
            return ""
        selected_hex = str(parsed.get("selected_hex", "")).strip().upper()
        if not selected_hex:
            return ""
        if not selected_hex.startswith("#"):
            selected_hex = f"#{selected_hex}"
        if not re.fullmatch(r"#[0-9A-F]{6}", selected_hex):
            return ""
        return selected_hex

    def _build_verified_color_instruction(self, color_evidence: list[dict[str, str]]) -> str:
        """Build deterministic color repair instruction from verified evidence."""
        pairs = []
        for item in color_evidence:
            series = item.get("series", "unknown_series")
            selected_hex = item.get("selected_hex", "")
            pairs.append(f"{series} -> {selected_hex}")
        evidence_text = "; ".join(pairs)
        return (
            "Update chart colors using verified color evidence: "
            f"{evidence_text}. "
            "Use these exact HEX values only. Keep all data values, series order, "
            "category order, bar heights, axis settings, and layout unchanged unless "
            "another repair target explicitly instructs otherwise."
        )

    def _update_color_diagnosis_with_verified_evidence(
        self,
        diagnosis: dict[str, Any],
        color_instruction: str,
        color_evidence: list[dict[str, str]],
    ) -> None:
        """Mirror deterministic color evidence into the normalized diagnosis block."""
        dimensions = diagnosis.get("dimensions")
        if not isinstance(dimensions, dict):
            return
        color_dimension = dimensions.get("color_consistency")
        if not isinstance(color_dimension, dict):
            return
        color_dimension["suggestion"] = color_instruction
        color_dimension["evidence"] = {
            "verified_color_evidence": list(color_evidence),
        }

    def _save_code_repair_input(self, request: CodeRepairRequest) -> Path:
        """Persist the exact request passed from VisualJudge to CodeRepair."""
        artifact_path = resolve_pipeline_artifact_path(
            request.generator_output.saved_code_path,
            "code_repair_input",
        )
        save_json_artifact(
            artifact_path,
            {
                "generator_output": request.generator_output,
                "execution_result": request.execution_result,
                "visual_judge_result": request.visual_judge_result,
            },
        )
        log_kv(
            self.logger,
            "code_repair_input_saved",
            artifact_path=str(artifact_path),
        )
        return artifact_path

    def _run_repaired_code(
        self,
        generator_output: CodeGeneratorOutput,
        repair_result: CodeRepairResult,
        png_stem: str,
    ) -> CodeExecutionResult:
        """Persist repaired code and execute one repair rendering round."""
        case_dir = Path(generator_output.saved_code_path).parent
        repaired_code_path = case_dir / f"direct_repair_{png_stem}_round1.py"
        repaired_code_path.write_text(repair_result.new_code, encoding="utf-8")
        repaired_generator_output = generator_output.__class__(
            generated_code=repair_result.new_code,
            saved_code_path=str(repaired_code_path),
            source_image_path=generator_output.source_image_path,
        )
        repaired_execution_result = self.code_runner.run(repaired_generator_output)
        log_kv(
            self.logger,
            "repair_round_executed",
            repaired_code_path=str(repaired_code_path),
            success=repaired_execution_result.success,
            rendered_image_path=repaired_execution_result.rendered_image_path,
            comparison_image_path=repaired_execution_result.comparison_image_path,
        )
        return repaired_execution_result
