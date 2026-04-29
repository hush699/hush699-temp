"""Prompt construction for one model-guided tool execution step."""

from __future__ import annotations

import base64
import json
from pathlib import Path

from src.schemas.core import ExecutionStepModelInput
from src.schemas.model import ImageContentPart, ModelMessage, TextContentPart


class ExecutionStepPromptBuilder:
    """Build prompts for model-guided execution of a single plan step."""

    def build_messages(self, model_input: ExecutionStepModelInput) -> list[ModelMessage]:
        """Build system and user messages for one step-level tool decision."""
        system_prompt = self._build_system_prompt(model_input.step.tool_name)
        user_content = self._build_user_content(model_input)
        return [
            ModelMessage(role="system", content=system_prompt),
            ModelMessage(role="user", content=user_content),
        ]

    def _build_user_content(
        self,
        model_input: ExecutionStepModelInput,
    ) -> str | list[TextContentPart | ImageContentPart]:
        """Build tool-specific user prompt content."""
        if model_input.step.tool_name == "axis_tool":
            image_path = str(model_input.tool_contract.get("axis_reference_image_path", "")).strip()
            goal_context = model_input.tool_contract.get("goal_context", {})
            if not isinstance(goal_context, dict):
                goal_context = {}
            resolved_goal = str(goal_context.get("goal", "")).strip() or str(model_input.step.purpose or "").strip()
            resolved_target_ref = (
                str(goal_context.get("recipe_target_ref", "")).strip()
                or str(model_input.step.target_ref or "").strip()
            )
            axis_payload = {
                "task": (
                    "Infer likely axis start/end tendency from the chart image. "
                    "Then choose probe values whose guide lines will most help boundary judgement."
                ),
                "goal": resolved_goal,
                "target_ref": resolved_target_ref,
                "last_error": model_input.last_error,
            }
            text_prompt = (
                "For the specified axis, choose probe values that help determine start/end range from the chart.\n"
                f"{json.dumps(axis_payload, ensure_ascii=False, indent=2)}"
            )
            if image_path and Path(image_path).exists():
                return [
                    TextContentPart(text=text_prompt),
                    ImageContentPart(image_url=self._image_to_data_url(Path(image_path))),
                ]
            return text_prompt
        if model_input.step.tool_name == "segment_from_bbox":
            image_path = str(model_input.tool_contract.get("segment_reference_image_path", "")).strip()
            goal_context = model_input.tool_contract.get("goal_context", {})
            if not isinstance(goal_context, dict):
                goal_context = {}
            segment_context = model_input.tool_contract.get("segment_context", {})
            if not isinstance(segment_context, dict):
                segment_context = {}
            resolved_goal = str(goal_context.get("goal", "")).strip() or str(model_input.step.purpose or "").strip()
            resolved_target_ref = (
                str(goal_context.get("recipe_target_ref", "")).strip()
                or str(model_input.step.target_ref or "").strip()
            )
            segment_payload = {
                "task": (
                    "Use the chart image and candidate bboxes to infer the target object's bbox. "
                    "Return one normalized bbox for downstream segmentation."
                ),
                "goal": resolved_goal,
                "target_ref": resolved_target_ref,
                "candidate_bboxes": segment_context.get("candidate_bboxes", []),
                "layout_hints": segment_context.get("layout_hints", {}),
                "last_error": model_input.last_error,
            }
            text_prompt = (
                "Infer the target bbox from chart image + candidate bboxes.\n"
                f"{json.dumps(segment_payload, ensure_ascii=False, indent=2)}\n"
                'Return bbox_xyxy_norm: [x1, y1, x2, y2] in "tool_args".'
            )
            if image_path and Path(image_path).exists():
                return [
                    TextContentPart(text=text_prompt),
                    ImageContentPart(image_url=self._image_to_data_url(Path(image_path))),
                ]
            return text_prompt
        user_payload = {
            "step": {
                "step_id": model_input.step.step_id,
                "tool_name": model_input.step.tool_name,
                "purpose": model_input.step.purpose,
                "target_ref": model_input.step.target_ref,
                "requires_grounding": model_input.step.requires_grounding,
            },
            "target_ref": model_input.target_ref,
            "tool_contract": model_input.tool_contract,
            "history": [
                {
                    "attempt_index": item.attempt_index,
                    "tool_name": item.tool_name,
                    "accepted": item.accepted,
                    "verifier_note": item.verifier_note,
                    "error": item.error,
                }
                for item in model_input.history
            ],
            "last_error": model_input.last_error,
        }
        user_prompt = (
            "Decide tool args for the next single execution step using this JSON input.\n"
            f"{json.dumps(user_payload, ensure_ascii=False, indent=2)}"
        )
        return user_prompt

    def _image_to_data_url(self, path: Path) -> str:
        """Encode a local image file as data URL for multimodal user content."""
        suffix = path.suffix.lower()
        if suffix in {".jpg", ".jpeg"}:
            mime = "image/jpeg"
        elif suffix == ".webp":
            mime = "image/webp"
        else:
            mime = "image/png"
        payload = base64.b64encode(path.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{payload}"

    def _build_system_prompt(self, tool_name: str) -> str:
        """Build a common execution prompt with one tool-specific rule block."""
        base_lines = [
            "Return strictly one JSON object.",
            "Decide semantic tool arguments for this step.",
            "Output schema:",
            "{",
            '  "tool_name": "<string>",',
            '  "tool_args": { ... },',
            '  "why": "<short reason>",',
            '  "need_retry": <true|false>',
            "}",
            "Common rules:",
            "- tool_name must equal step.tool_name unless explicit recovery is necessary.",
            "- Keep tool_args minimal and executable.",
            "- Follow the model-visible contract in the input payload.",
            "- If last_error is non-empty, improve arguments for retry.",
            f"Tool-specific rules for `{tool_name}`:",
        ]
        tool_lines = self._tool_specific_rules(tool_name)
        return "\n".join(base_lines + tool_lines)

    def _tool_specific_rules(self, tool_name: str) -> list[str]:
        """Return dedicated rules for the current tool only."""
        if tool_name == "axis_tool":
            return [
                "- Primary goal: estimate code-usable axis start/end values, not only visible ticks.",
                '- tool_args MUST include axis ("x" or "y"), target_role ("range_estimation"), and probe_values (list[float]).',
                "- Always prefer target_role='range_estimation' for axis-range tasks.",
                "- Use the chart image as primary evidence to infer likely lower/upper bound behavior.",
                "- probe_values should bracket both edges: include values below first visible tick and above last visible tick.",
                "- Do not keep probe_values empty unless the image is truly insufficient.",
                "- Output args must support downstream range code generation (for example set_ylim/set_xlim decisions).",
                "- Do not return runtime path fields; runtime injects image/output/ocr paths.",
            ]
        if tool_name == "segment_from_bbox":
            return [
                "- Use step.target_ref and step.purpose to infer the intended region, then return bbox_xyxy_norm as 4 normalized floats in [0,1].",
                "- Treat tool_contract.goal_context.goal as the primary target semantics (for example: rightmost blue marker), not only generic marker/region text.",
                "- Use tool_contract.segment_context.candidate_bboxes as OCR text/number anchors only; they are not visual markers, bars, lines, points, pie segments, or chart symbols.",
                "- For legend marker targets, candidate_bboxes usually identify the label text, not the marker itself.",
                "- In standard legends, the marker is usually immediately LEFT of the matching label text bbox, with a similar vertical span.",
                "- Do not return the label text bbox itself for a legend marker target; infer a small bbox just left of the label text bbox.",
                "- Use tool_contract.segment_context.layout_hints for relative-location inference (plot area, rightmost x-label, legend region).",
                "- Prefer candidates whose text semantics and relative layout best match the target intent.",
                "- Use spatial reasoning across candidates (position, proximity, cluster pattern, scale) to pick the most likely region.",
                "- Prefer precise local boxes that isolate the target region and remain useful for downstream color extraction.",
                "- Do not return full-image [0,0,1,1] for local targets (marker, legend, region, errorpoint, point).",
                "- Do not return runtime path fields; runtime injects image/output/label.",
            ]
        if tool_name == "verify_tool":
            return [
                "- Use latest segment artifacts to verify target usability.",
                "- Align judgement with tool_contract.goal_context.goal as the required target objective.",
                "- If mask does not match target, set need_retry=true and refine box-related args.",
                "- Keep context concise and relevant to verification.",
                "- Do not return runtime path fields; runtime injects image/mask/overlay.",
            ]
        if tool_name == "nemotron_bbox_ocr_tool":
            return [
                "- This is a local preparation tool. If called, keep tool_args empty.",
                "- Do not invent runtime/path keys.",
            ]
        return [
            "- Follow the tool contract strictly and keep args minimal.",
        ]
