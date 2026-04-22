"""Tests for execution-only runner helpers."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from src.execution.execution_only_runner import (
    build_mock_plan_from_manifest,
    load_case_manifest,
    run_execution_only_case,
)
from src.tools.tool_registry import build_default_tool_registry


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
        self.assertEqual(plan.planner_note, "mock_plan_from_case_manifest")
        self.assertEqual([step.tool_name for step in plan.steps], manifest["plan_steps"])
        self.assertEqual(plan.steps[1].target_ref, "axis")
        self.assertEqual(plan.steps[2].target_ref, "region")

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


if __name__ == "__main__":
    unittest.main()
