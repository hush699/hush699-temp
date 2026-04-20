"""Tests for the Nemotron bbox tool wrapper."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.tools.nemotron_bbox_tool import NemotronBBoxTool


class _FakeModel:
    """Lightweight fake model for tool wrapper tests."""

    threshold = 0.25
    labels = ["title", "legend"]
    device = "cpu"


class _FakeBox:
    """Fake tensor-like box object that mimics `tolist()`."""

    def __init__(self, values: list[float]) -> None:
        """Initialize with raw coordinates."""
        self._values = values

    def tolist(self) -> list[float]:
        """Return list values."""
        return list(self._values)


class NemotronBBoxToolTest(unittest.TestCase):
    """Verify thin-wrapper behavior around external Nemotron runtime."""

    def test_run_raises_when_image_missing(self) -> None:
        """Tool should fail fast if the input PNG does not exist."""
        tool = NemotronBBoxTool()
        with self.assertRaises(FileNotFoundError):
            tool.run("missing_chart.png")

    def test_run_returns_structured_detections(self) -> None:
        """Tool should convert postprocessed detections to schema output."""
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "chart.png"
            image_path.write_bytes(b"fake")

            tool = NemotronBBoxTool()

            def fake_postprocess(_preds: object, _thresh: float, _labels: list[str]) -> tuple:
                """Return deterministic fake detections."""
                return (
                    [_FakeBox([0.1, 0.2, 0.3, 0.4])],
                    [1],
                    [0.92],
                )

            with patch.object(
                NemotronBBoxTool,
                "_load_runtime_and_predict",
                return_value=(_FakeModel(), fake_postprocess, object()),
            ):
                result = tool.run(str(image_path))

        self.assertEqual(result.detector, "nvidia/nemotron-graphic-elements-v1")
        self.assertEqual(result.device, "cpu")
        self.assertEqual(len(result.detections), 1)
        self.assertEqual(result.detections[0].label, "legend")
        self.assertAlmostEqual(result.detections[0].score, 0.92)
        self.assertEqual(result.detections[0].box, [0.1, 0.2, 0.3, 0.4])


if __name__ == "__main__":
    unittest.main()

