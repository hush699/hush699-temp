"""Central tool registry for evidence planning and execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass(slots=True)
class ToolSpec:
    """Structured description of one available tool."""

    name: str
    description: str
    requires_grounding: bool
    input_contract: Dict[str, str] = field(default_factory=dict)
    output_contract: Dict[str, str] = field(default_factory=dict)


class ToolRegistry:
    """In-memory registry for tool metadata lookups."""

    def __init__(self, specs: List[ToolSpec]) -> None:
        """Initialize registry from a list of specs."""
        self._spec_by_name = {spec.name: spec for spec in specs}

    def get(self, name: str) -> ToolSpec | None:
        """Return tool spec by name if present."""
        return self._spec_by_name.get(name)

    def has(self, name: str) -> bool:
        """Return whether a tool is registered."""
        return name in self._spec_by_name

    def list_names(self) -> List[str]:
        """Return registered tool names in insertion order."""
        return list(self._spec_by_name.keys())


def build_default_tool_registry() -> ToolRegistry:
    """Build the default evidence-tool registry for current pipeline."""
    specs = [
        ToolSpec(
            name="nemotron_bbox_ocr_tool",
            description="Extract chart element bboxes and OCR text evidence from gt image.",
            requires_grounding=False,
            input_contract={
                "evidence_goal": "string",
                "case_dir": "string",
                "png_stem": "string",
                "gt_image_path": "string",
                "generated_image_path": "string",
            },
            output_contract={
                "tool_history_path": "string",
                "labeled_image_path": "string",
                "ocr_tool_history_path": "string",
                "ocr_crops_dir": "string",
                "num_detections": "int",
                "num_ocr_items": "int",
                "grounding_bbox_xyxy_norm": "list[float](optional)",
            },
        ),
        ToolSpec(
            name="segment_from_bbox",
            description="Run SAM segmentation over grounded bbox and export mask/overlay artifacts.",
            requires_grounding=True,
            input_contract={
                "bbox_xyxy_norm": "list[float]",
                "segment_context": "dict(optional, bbox-only candidate summary from bbox_ocr)",
            },
            output_contract={
                "summary_json_path": "string",
                "mask_path": "string",
                "overlay_path": "string",
                "mask_area_pixels": "int",
                "grounding_bbox_xyxy_norm": "list[float]",
            },
        ),
        ToolSpec(
            name="axis_tool",
            description="Analyze axis ticks/scale and produce axis-focused evidence artifacts.",
            requires_grounding=False,
            input_contract={
                "axis": "string(y|x)",
                "target_role": "string",
                "probe_values": "list[float]",
            },
            output_contract={
                "visible_ticks": "list[float]",
                "tick_step": "float",
                "estimated_axis_min": "float(optional)",
                "estimated_axis_max": "float(optional)",
                "suggested_axis_range": "list[float](optional)",
                "suggested_axis_code": "string(optional)",
                "axis_focus_path": "string(optional)",
                "axis_focus_guided_path": "string(optional)",
            },
        ),
        ToolSpec(
            name="axis_confirm_tool",
            description="Confirm final axis start/end from axis guided image and numeric probe context.",
            requires_grounding=False,
            input_contract={
                "image_path": "string",
                "target_description": "string",
                "axis_payload": "object",
                "context": "dict(optional)",
            },
            output_contract={
                "axis": "string(y|x)",
                "confirmed_axis_min": "float",
                "confirmed_axis_max": "float",
                "confirmed_axis_range": "list[float]",
                "confirmed_axis_code": "string",
                "notes": "string",
                "decision_mode": "string(model|fallback)",
            },
        ),
        ToolSpec(
            name="verify_tool",
            description="Verify segmented target usability and optionally refine bbox.",
            requires_grounding=False,
            input_contract={
                "image_path": "string",
                "target_description": "string",
                "current_box_xyxy_norm": "list[float]",
                "mask_path": "string",
                "overlay_path": "string",
                "context": "dict",
            },
            output_contract={
                "ready_for_next_step": "bool",
                "needs_refinement": "bool",
                "refined_box_xyxy_norm": "list[float]",
                "notes": "string",
                "isolated_crop_path": "string(optional)",
            },
        ),
        ToolSpec(
            name="color_tool",
            description="Run dual-method masked color extraction and select final target color from merged candidates.",
            requires_grounding=False,
            input_contract={
                "image_path": "string",
                "mask_path": "string",
                "selection_image_path": "string(optional, segmented overlay/crop for visual disambiguation)",
                "quantize_bin_size": "int(optional)",
                "top_k": "int(optional)",
            },
            output_contract={
                "sample_pixel_count": "int",
                "quantization_enabled": "bool",
                "quantize_bin_size": "int",
                "unique_color_count": "int",
                "color_candidates": "list[dict(hex, score, ratio_raw, ratio_quantized, support_methods)]",
                "color_distribution_hex": "list[dict(hex, ratio)](compat)",
                "extraction_methods": "dict(distribution_ratio, distribution_ratio_quantized)",
                "selected_hex": "string",
            },
        ),
    ]
    return ToolRegistry(specs)
