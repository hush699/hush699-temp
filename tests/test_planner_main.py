"""Tests for the EvidencePlanner-only CLI entry point."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import planner_main
from src.schemas.core import EvidencePlan, EvidencePlanStep, RecipePlanItem


class PlannerMainEntryTest(unittest.TestCase):
    """Verify planner CLI argument wiring and artifact persistence."""

    def test_main_reads_triage_artifact_and_writes_planner_artifact(self) -> None:
        """CLI should map triage JSON into planner input and persist planner output."""
        fake_plan = EvidencePlan(
            evidence_goal="Local Region Evidence: segment legend region",
            recipes=[
                RecipePlanItem(
                    name="axis_range_recipe",
                    target_ref="axis",
                    goal="estimate axis range",
                )
            ],
            steps=[
                EvidencePlanStep(
                    step_id="step_1",
                    tool_name="nemotron_bbox_ocr_tool",
                    purpose="collect bbox+ocr",
                    target_ref="legend",
                    requires_grounding=False,
                )
            ],
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            previous_cwd = os.getcwd()
            try:
                os.chdir(temp_dir)
                case_dir = Path("output") / "planner_test" / "3d_21"
                case_dir.mkdir(parents=True, exist_ok=True)
                triage_path = case_dir / "triage_3d_21.json"
                triage_path.write_text(
                    json.dumps(
                        {
                            "route": "tool_assisted",
                            "suspected_failure_type": "legend_mismatch",
                            "reason": "Need region-level evidence",
                            "evidence_goals": [
                                {
                                    "target_ref": "legend",
                                    "evidence_type": "Local Region Evidence",
                                    "reason": "segment legend region",
                                    "priority": 1,
                                }
                            ],
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )

                with patch("src.planner_main.EvidencePlanner") as mock_planner_class:
                    mock_planner = mock_planner_class.return_value
                    mock_planner.run.return_value = fake_plan

                    with patch(
                        "sys.argv",
                        [
                            "python",
                            "--image",
                            "3d_21.png",
                            "--exp",
                            "planner_test",
                        ],
                    ):
                        exit_code = planner_main.main()

                self.assertEqual(exit_code, 0)
                planner_input = mock_planner.run.call_args.args[0]
                self.assertEqual(planner_input.route, "tool_assisted")
                self.assertEqual(len(planner_input.evidence_goals), 1)
                self.assertTrue(planner_input.constraints.allow_segmentation)

                planner_artifact_path = case_dir / "planner_3d_21.json"
                self.assertTrue(planner_artifact_path.exists())
                planner_payload = json.loads(planner_artifact_path.read_text(encoding="utf-8"))
                self.assertEqual(planner_payload["plan"]["recipes"][0]["name"], "axis_range_recipe")
                self.assertEqual(planner_payload["plan"]["steps"][0]["tool_name"], "nemotron_bbox_ocr_tool")
            finally:
                os.chdir(previous_cwd)

    def test_main_supports_cases_dir_batch_mode(self) -> None:
        """When --image is omitted, planner_main should process all triage-ready cases under --cases-dir."""
        fake_plan = EvidencePlan(
            evidence_goal="Local Region Evidence: segment legend region",
            recipes=[
                RecipePlanItem(
                    name="axis_range_recipe",
                    target_ref="axis",
                    goal="estimate axis range",
                )
            ],
            steps=[
                EvidencePlanStep(
                    step_id="step_1",
                    tool_name="nemotron_bbox_ocr_tool",
                    purpose="collect bbox+ocr",
                    target_ref="legend",
                    requires_grounding=False,
                )
            ],
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            previous_cwd = os.getcwd()
            try:
                os.chdir(temp_dir)
                cases_dir = Path("output") / "planner_batch_test"
                for stem in ("3d_21", "3d_22"):
                    case_dir = cases_dir / stem
                    case_dir.mkdir(parents=True, exist_ok=True)
                    (case_dir / f"triage_{stem}.json").write_text(
                        json.dumps(
                            {
                                "route": "tool_assisted",
                                "reason": "Need region-level evidence",
                                "evidence_goals": [
                                    {
                                        "target_ref": "legend",
                                        "evidence_type": "Local Region Evidence",
                                        "reason": "segment legend region",
                                        "priority": 1,
                                    }
                                ],
                            },
                            ensure_ascii=False,
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                with patch("src.planner_main.EvidencePlanner") as mock_planner_class:
                    mock_planner = mock_planner_class.return_value
                    mock_planner.run.return_value = fake_plan
                    with patch(
                        "sys.argv",
                        [
                            "python",
                            "--exp",
                            "planner_batch_test",
                            "--cases-dir",
                            str(cases_dir),
                        ],
                    ):
                        exit_code = planner_main.main()
                self.assertEqual(exit_code, 0)
                self.assertEqual(mock_planner.run.call_count, 2)
                self.assertTrue((cases_dir / "3d_21" / "planner_3d_21.json").exists())
                self.assertTrue((cases_dir / "3d_22" / "planner_3d_22.json").exists())
            finally:
                os.chdir(previous_cwd)


if __name__ == "__main__":
    unittest.main()
