"""Verification layer for tool outputs before they become evidence."""

from __future__ import annotations

import json
from typing import List

from src.execution.logging_utils import get_logger, log_kv
from src.schemas.core import ToolOutput, VerifiedToolOutput


class ToolOutputVerifier:
    """Verify tool outputs before they are accepted as evidence."""

    def __init__(self) -> None:
        """Initialize the verifier."""
        self.logger = get_logger(__name__)

    def run(self, tool_outputs: List[ToolOutput]) -> List[VerifiedToolOutput]:
        """Verify each tool output and convert it into a verified form."""
        verified: list[VerifiedToolOutput] = []
        for item in tool_outputs:
            if not item.payload.strip():
                continue
            payload = self._parse_payload(item.payload)
            if payload is None:
                continue
            note = self._validate_by_tool(item.tool_name, payload)
            if not note:
                continue
            verified.append(
                VerifiedToolOutput(
                    tool_name=item.tool_name,
                    payload=item.payload,
                    verifier_note=note,
                )
            )
        log_kv(self.logger, "tool_outputs_verified", count=len(verified))
        return verified

    def _parse_payload(self, payload: str) -> dict | None:
        """Parse tool payload JSON safely."""
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError:
            return None
        if not isinstance(parsed, dict):
            return None
        return parsed

    def _validate_by_tool(self, tool_name: str, payload: dict) -> str:
        """Return verifier note when payload satisfies minimal contracts."""
        if tool_name == "nemotron_bbox_ocr_tool":
            required_keys = ("tool_history_path", "ocr_tool_history_path", "num_ocr_items")
            if all(key in payload for key in required_keys):
                return "verified_bbox_ocr_payload"
            return ""
        if tool_name == "segment_from_bbox":
            bbox = payload.get("grounding_bbox_xyxy_norm")
            required_keys = ("summary_json_path", "mask_path", "overlay_path", "mask_area_pixels")
            if all(key in payload for key in required_keys) and isinstance(bbox, list) and len(bbox) == 4:
                return "verified_segment_payload"
            return ""
        if tool_name == "axis_tool":
            if "visible_ticks" in payload and "tick_step" in payload:
                return "verified_axis_payload"
            return ""
        if tool_name == "verify_tool":
            bbox = payload.get("refined_box_xyxy_norm")
            required_keys = ("ready_for_next_step", "needs_refinement", "confidence", "reason")
            if all(key in payload for key in required_keys) and isinstance(bbox, list) and len(bbox) == 4:
                return "verified_verify_payload"
            return ""
        if tool_name == "color_tool":
            if "sample_pixel_count" in payload:
                return "verified_color_payload"
            return ""
        if tool_name == "legend_color_mask_tool":
            required_keys = (
                "summary_json_path",
                "output_count",
                "outputs",
                "mask_path",
                "masked_image_path",
                "replaced_pixel_count",
            )
            if not all(key in payload for key in required_keys):
                return ""
            output_count = payload.get("output_count")
            outputs = payload.get("outputs")
            if not isinstance(output_count, int) or output_count < 1:
                return ""
            if not isinstance(outputs, list) or not outputs:
                return ""
            if output_count != len(outputs):
                return ""
            return "verified_legend_color_mask_payload"
        return "verified_unknown_tool_payload"
