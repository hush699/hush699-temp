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
                "image_path": "string",
                "bbox_xyxy_norm": "list[float]",
                "output_dir": "string",
                "label": "string(optional)",
            },
            output_contract={
                "summary_json_path": "string",
                "mask_path": "string",
                "overlay_path": "string",
                "mask_area_pixels": "int",
                "grounding_bbox_xyxy_norm": "list[float]",
            },
        ),
    ]
    return ToolRegistry(specs)
