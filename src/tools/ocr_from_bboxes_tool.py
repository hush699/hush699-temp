"""OCR enrichment tool for bbox detection JSON artifacts."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import sys

from src.execution.logging_utils import get_logger, log_kv


@dataclass(slots=True)
class OcrFromBboxesResult:
    """Structured result of OCR enrichment over bbox detections."""

    output_json_path: str
    crops_dir: str
    num_items: int


class OcrFromBboxesTool:
    """Run OCR over bbox detections and output text-enriched JSON."""

    def __init__(
        self,
        script_path: str | Path | None = None,
        python_executable: str | Path | None = None,
        languages: list[str] | None = None,
        expand: float = 0.01,
        min_text_confidence: float = 0.0,
    ) -> None:
        """Initialize the OCR tool wrapper."""
        default_script = Path(__file__).resolve().parent / "ocr_text" / "run_ocr.py"
        self.script_path = Path(
            script_path or os.environ.get("CHARTCRAFT_OCR_SCRIPT_PATH", str(default_script))
        )
        self.python_executable = str(python_executable or sys.executable)
        self.languages = languages or ["en"]
        self.expand = expand
        self.min_text_confidence = min_text_confidence
        self.logger = get_logger(__name__)

    def run(
        self,
        image_path: str,
        detections_json_path: str,
        output_json_path: str,
        save_crops_dir: str,
    ) -> OcrFromBboxesResult:
        """Run OCR enrichment for one image + detections JSON pair."""
        script_path = self.script_path.resolve()
        if not script_path.exists():
            raise FileNotFoundError(
                f"OCR wrapper script not found: {script_path}. "
                "Set CHARTCRAFT_OCR_SCRIPT_PATH to the correct run_ocr.py path."
            )

        output_path = Path(output_json_path)
        crops_dir = Path(save_crops_dir)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        crops_dir.mkdir(parents=True, exist_ok=True)

        command = [
            self.python_executable,
            str(script_path),
            "--image",
            image_path,
            "--detections-json",
            detections_json_path,
            "--output-json",
            str(output_path),
            "--save-crops-dir",
            str(crops_dir),
            "--expand",
            str(self.expand),
            "--min-text-confidence",
            str(self.min_text_confidence),
            "--languages",
            *self.languages,
        ]
        completed = subprocess.run(command, check=False)
        if completed.returncode != 0:
            raise RuntimeError(f"OCR command failed with return code {completed.returncode}")

        if not output_path.exists():
            raise RuntimeError(f"OCR command did not create output JSON: {output_path}")

        document = json.loads(output_path.read_text(encoding="utf-8"))
        num_items = int(document.get("num_detections", len(document.get("items", []))))
        result = OcrFromBboxesResult(
            output_json_path=str(output_path),
            crops_dir=str(crops_dir),
            num_items=num_items,
        )
        log_kv(
            self.logger,
            "ocr_from_bboxes_tool_completed",
            output_json_path=result.output_json_path,
            crops_dir=result.crops_dir,
            num_items=result.num_items,
        )
        return result
