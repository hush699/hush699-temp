"""Tool execution for the smallest working pipeline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import List

from src.execution.logging_utils import get_logger, log_kv
from src.schemas.core import ToolOutput, ToolRunRequest
from src.tools.nemotron_bbox_tool import NemotronBBoxTool
from src.tools.ocr_from_bboxes_tool import OcrFromBboxesTool
from PIL import Image, ImageDraw


class ToolRunner:
    """Execute tool calls for evidence gathering and persist tool artifacts."""

    def __init__(
        self,
        bbox_tool: NemotronBBoxTool | None = None,
        ocr_tool: OcrFromBboxesTool | None = None,
    ) -> None:
        """Initialize the tool runner."""
        self.logger = get_logger(__name__)
        self.bbox_tool = bbox_tool or NemotronBBoxTool()
        self.ocr_tool = ocr_tool or OcrFromBboxesTool()

    def run(self, request: ToolRunRequest) -> List[ToolOutput]:
        """Run tool calls for one evidence goal and persist raw tool JSON outputs."""
        case_dir = Path(request.case_dir)
        tool_history_dir = case_dir / "tool_history"
        tool_history_dir.mkdir(parents=True, exist_ok=True)

        bbox_result = self.bbox_tool.run(request.gt_image_path)
        tool_json_path = tool_history_dir / f"_tmp_tool_bbox_{request.png_stem}.json"
        labeled_image_path = tool_history_dir / f"tool_bbox_labeled_{request.png_stem}.png"
        self._save_labeled_bbox_image(
            image_path=request.gt_image_path,
            detections=bbox_result.detections,
            output_path=labeled_image_path,
        )
        tool_json_path.write_text(
            json.dumps(
                {
                    "tool_name": "nemotron_bbox_tool",
                    "evidence_goal": request.evidence_goal,
                    "input_gt_image_path": request.gt_image_path,
                    "input_generated_image_path": request.generated_image_path,
                    "detector": bbox_result.detector,
                    "device": bbox_result.device,
                    "labeled_image_path": str(labeled_image_path),
                    "num_detections": len(bbox_result.detections),
                    "detections": [
                        {
                            "label": detection.label,
                            "score": detection.score,
                            "box": detection.box,
                        }
                        for detection in bbox_result.detections
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        ocr_json_path = tool_history_dir / f"tool_bbox_ocr_{request.png_stem}.json"
        ocr_crops_dir = tool_history_dir / f"ocr_crops_{request.png_stem}"
        ocr_result = self.ocr_tool.run(
            image_path=request.gt_image_path,
            detections_json_path=str(tool_json_path),
            output_json_path=str(ocr_json_path),
            save_crops_dir=str(ocr_crops_dir),
        )
        if tool_json_path.exists():
            try:
                tool_json_path.unlink()
            except OSError as exc:
                # Do not fail the whole bbox+ocr step when tmp cleanup is blocked by OS/file lock.
                log_kv(
                    self.logger,
                    "tool_runner_tmp_cleanup_failed",
                    tmp_path=str(tool_json_path),
                    reason=str(exc),
                )

        outputs = [
            ToolOutput(
                tool_name="nemotron_bbox_ocr_tool",
                payload=json.dumps(
                    {
                        "tool_history_path": ocr_result.output_json_path,
                        "labeled_image_path": str(labeled_image_path),
                        "ocr_tool_history_path": ocr_result.output_json_path,
                        "ocr_crops_dir": ocr_result.crops_dir,
                        "num_detections": len(bbox_result.detections),
                        "num_ocr_items": ocr_result.num_items,
                    },
                    ensure_ascii=False,
                ),
            )
        ]
        log_kv(
            self.logger,
            "tool_runner_completed",
            evidence_goal=request.evidence_goal,
            ocr_tool_history_path=ocr_result.output_json_path,
            labeled_image_path=str(labeled_image_path),
            detection_count=len(bbox_result.detections),
            ocr_item_count=ocr_result.num_items,
        )
        return outputs

    def _save_labeled_bbox_image(
        self,
        image_path: str,
        detections: list,
        output_path: Path,
    ) -> None:
        """Render bbox detections with labels on the source image and save PNG."""
        image = Image.open(image_path).convert("RGB")
        draw = ImageDraw.Draw(image)
        width, height = image.size
        for detection in detections:
            x1, y1, x2, y2 = detection.box
            if max(abs(x1), abs(y1), abs(x2), abs(y2)) <= 1.5:
                x1 *= width
                x2 *= width
                y1 *= height
                y2 *= height
            x1_i = int(max(0, min(width - 1, round(x1))))
            y1_i = int(max(0, min(height - 1, round(y1))))
            x2_i = int(max(0, min(width - 1, round(x2))))
            y2_i = int(max(0, min(height - 1, round(y2))))
            draw.rectangle((x1_i, y1_i, x2_i, y2_i), outline=(255, 64, 64), width=2)
            label_text = f"{detection.label}:{detection.score:.2f}"
            draw.text((x1_i + 2, max(0, y1_i - 12)), label_text, fill=(255, 64, 64))
        image.save(output_path)
