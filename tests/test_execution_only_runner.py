"""Tests for execution-only runner helpers."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image
from src.execution.execution_only_runner import (
    build_mock_plan_from_manifest,
    load_case_manifest,
    run_execution_only_case,
)
from src.schemas.core import ToolExecutionAttempt
from src.tools.tool_registry import build_default_tool_registry


class _FakeExecutionLoop:
    """Fake execution loop for execution-only end-to-end regression tests."""

    def __init__(self, *args, **kwargs) -> None:
        """Expose model-enabled status and ignore runtime deps."""
        self.step_model = SimpleNamespace(model_enabled=True, model_disable_reason="")

    def run(self, request, plan, memory, stop_on_step_failure=True) -> list[ToolExecutionAttempt]:
        """Return deterministic accepted attempts and seed memory for formatter."""
        attempts: list[ToolExecutionAttempt] = []
        for index, step in enumerate(plan.steps, start=1):
            payload_obj: dict[str, object] = {"ok": True}
            if step.tool_name == "axis_tool":
                payload_obj.update(
                    {
                        "visible_ticks": [20.0, 30.0, 40.0, 50.0],
                        "estimated_axis_min": 15.0,
                        "axis_focus_path": str(Path(request.case_dir) / "tool_history" / "axis_focus.png"),
                    }
                )
            if step.tool_name == "color_tool":
                payload_obj.update(
                    {
                        "color_distribution_hex": [{"hex": "#000080", "ratio": 0.72}],
                        "selected_hex": "#000080",
                    }
                )
            attempt = ToolExecutionAttempt(
                step_id=step.step_id,
                tool_name=step.tool_name,
                purpose=step.purpose,
                attempt_index=index,
                accepted=True,
                verifier_note=f"verified_{step.tool_name}",
                payload=json.dumps(payload_obj, ensure_ascii=False),
                recipe_name=step.recipe_name,
            )
            attempts.append(attempt)
            memory.record_attempt(attempt)
        return attempts


class ExecutionOnlyRunnerTest(unittest.TestCase):
    """Validate manifest loading and mock plan construction."""

    def test_load_case_manifest_reads_json_object(self) -> None:
        """Case manifest loader should parse object payload."""
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir)
            payload = {"case_id": "errorpoint_14", "plan_steps": ["nemotron_bbox_ocr_tool"]}
            (case_dir / "case_manifest.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            loaded = load_case_manifest(case_dir)
            self.assertEqual(loaded["case_id"], "errorpoint_14")
            self.assertEqual(loaded["plan_steps"], ["nemotron_bbox_ocr_tool"])

    def test_build_mock_plan_uses_manifest_plan_steps(self) -> None:
        """Plan builder should map manifest steps to structured plan entries."""
        tool_registry = build_default_tool_registry()
        manifest = {
            "plan_steps": [
                "nemotron_bbox_ocr_tool",
                "axis_tool",
                "segment_from_bbox",
                "verify_tool",
                "color_tool",
            ]
        }
        plan = build_mock_plan_from_manifest("errorpoint_14", manifest, tool_registry)
        self.assertEqual(plan.evidence_goal, "execution-only:errorpoint_14")
        self.assertEqual([step.tool_name for step in plan.steps], manifest["plan_steps"])
        self.assertEqual(plan.steps[1].target_ref, "axis")
        self.assertEqual(plan.steps[2].target_ref, "region")

    def test_build_mock_plan_supports_structured_step_objects(self) -> None:
        """Plan builder should accept object-style steps with target/purpose overrides."""
        tool_registry = build_default_tool_registry()
        manifest = {
            "plan_steps": [
                "nemotron_bbox_ocr_tool",
                {
                    "tool_name": "segment_from_bbox",
                    "step_id": "step_segment_marker",
                    "target_ref": "marker",
                    "purpose": "Segment rightmost blue error-point marker only.",
                },
                {
                    "tool_name": "verify_tool",
                    "step_id": "step_verify_marker",
                    "target_ref": "marker",
                    "purpose": "Verify marker coverage for color extraction.",
                },
            ]
        }
        plan = build_mock_plan_from_manifest("errorpoint_14", manifest, tool_registry)
        self.assertEqual(len(plan.steps), 3)
        self.assertEqual(plan.steps[1].step_id, "step_segment_marker")
        self.assertEqual(plan.steps[1].target_ref, "marker")
        self.assertEqual(plan.steps[1].purpose, "Segment rightmost blue error-point marker only.")
        self.assertEqual(plan.steps[2].step_id, "step_verify_marker")
        self.assertEqual(plan.steps[2].target_ref, "marker")

    def test_build_mock_plan_compiles_axis_recipe(self) -> None:
        """Plan builder should compile `axis_range_recipe` into fixed steps."""
        tool_registry = build_default_tool_registry()
        manifest = {
            "recipe_name": "axis_range_recipe",
            "target_ref": "axis",
            "goal": "Estimate y-axis lower bound",
            "constraints": {"max_steps": 3},
        }
        plan = build_mock_plan_from_manifest("errorpoint_14", manifest, tool_registry)
        self.assertEqual(len(plan.recipes), 1)
        self.assertEqual(plan.recipes[0].name, "axis_range_recipe")
        self.assertEqual(
            [step.tool_name for step in plan.steps],
            ["nemotron_bbox_ocr_tool", "axis_tool", "axis_confirm_tool"],
        )

    def test_build_mock_plan_compiles_multiple_recipes_in_order(self) -> None:
        """Plan builder should compile manifest `recipe_names` sequentially."""
        tool_registry = build_default_tool_registry()
        manifest = {
            "recipe_names": ["axis_range_recipe", "color_mismatch_recipe"],
            "target_ref": "marker",
            "goal": "Estimate axis then extract marker color",
        }
        plan = build_mock_plan_from_manifest("errorpoint_14", manifest, tool_registry)
        self.assertEqual([item.name for item in plan.recipes], ["axis_range_recipe", "color_mismatch_recipe"])
        self.assertEqual(
            [step.tool_name for step in plan.steps],
            [
                "nemotron_bbox_ocr_tool",
                "axis_tool",
                "axis_confirm_tool",
                "nemotron_bbox_ocr_tool",
                "segment_from_bbox",
                "verify_tool",
                "color_tool",
            ],
        )

    def test_run_execution_only_case_requires_model_enabled(self) -> None:
        """Execution-only runner should fail fast when execution model is disabled."""
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir)
            (case_dir / "case_manifest.json").write_text(
                json.dumps(
                    {
                        "case_id": "demo_case",
                        "input_png": "ref.png",
                        "plan_steps": ["nemotron_bbox_ocr_tool"],
                        "loop_policy": {"max_attempts_per_step": 3},
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            Image.new("RGB", (8, 8), (255, 255, 255)).save(case_dir / "ref.png")
            with patch.dict(os.environ, {"CHARTCRAFT_ENABLE_EXECUTION_MODEL": "0"}, clear=False):
                with self.assertRaises(RuntimeError) as exc:
                    run_execution_only_case(str(case_dir))
            self.assertIn("requires execution model mode", str(exc.exception))

    def test_axis_range_recipe_e2e_produces_axis_evidence(self) -> None:
        """Execution-only runner should emit axis evidence when axis recipe is compiled."""
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir)
            (case_dir / "case_manifest.json").write_text(
                json.dumps(
                    {
                        "case_id": "axis_case",
                        "input_png": "ref.png",
                        "recipe_name": "axis_range_recipe",
                        "target_ref": "axis",
                        "goal": "Estimate y-axis lower bound",
                        "constraints": {"max_steps": 2},
                        "loop_policy": {"max_attempts_per_step": 2, "strict_stop": True},
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            Image.new("RGB", (8, 8), (255, 255, 255)).save(case_dir / "ref.png")
            with patch("src.execution.execution_only_runner.EvidenceToolExecutionLoop", _FakeExecutionLoop):
                artifact = run_execution_only_case(str(case_dir))
            payload = json.loads(Path(artifact).read_text(encoding="utf-8"))
            axis_records = [item for item in payload["evidence_records"] if "[axis_tool]" in item["summary"]]
            self.assertEqual(payload["plan"]["recipes"][0]["name"], "axis_range_recipe")
            self.assertEqual(payload["recipe_results"][0]["recipe_name"], "axis_range_recipe")
            self.assertTrue(axis_records)

    def test_color_mismatch_recipe_e2e_produces_selected_hex(self) -> None:
        """Execution-only runner should emit selected_hex when color recipe is compiled."""
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir)
            (case_dir / "case_manifest.json").write_text(
                json.dumps(
                    {
                        "case_id": "color_case",
                        "input_png": "ref.png",
                        "recipe_name": "color_mismatch_recipe",
                        "target_ref": "marker",
                        "goal": "Extract rightmost blue marker color",
                        "constraints": {"max_steps": 4},
                        "loop_policy": {"max_attempts_per_step": 3, "strict_stop": True},
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            Image.new("RGB", (8, 8), (255, 255, 255)).save(case_dir / "ref.png")
            with patch("src.execution.execution_only_runner.EvidenceToolExecutionLoop", _FakeExecutionLoop):
                artifact = run_execution_only_case(str(case_dir))
            payload = json.loads(Path(artifact).read_text(encoding="utf-8"))
            color_attempts = [item for item in payload["step_attempts"] if item["tool_name"] == "color_tool"]
            self.assertEqual(payload["plan"]["recipes"][0]["name"], "color_mismatch_recipe")
            self.assertEqual(payload["recipe_results"][0]["recipe_name"], "color_mismatch_recipe")
            self.assertTrue(color_attempts)
            parsed_payload = json.loads(color_attempts[0]["payload"])
            self.assertEqual(parsed_payload.get("selected_hex"), "#000080")


if __name__ == "__main__":
    unittest.main()
