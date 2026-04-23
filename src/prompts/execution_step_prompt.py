"""Prompt construction for one model-guided tool execution step."""

from __future__ import annotations

import json

from src.schemas.core import ExecutionStepModelInput
from src.schemas.model import ModelMessage


class ExecutionStepPromptBuilder:
    """Build prompts for model-guided execution of a single plan step."""

    def build_messages(self, model_input: ExecutionStepModelInput) -> list[ModelMessage]:
        """Build system and user messages for one step-level tool decision."""
        system_prompt = (
            "You are the ExecutionStepModel in a chart-repair pipeline.\n"
            "Return strictly one JSON object.\n"
            "Do not call tools directly. Only decide tool args.\n"
            "Output schema:\n"
            "{\n"
            '  "tool_name": "<string>",\n'
            '  "tool_args": { ... },\n'
            '  "why": "<short reason>",\n'
            '  "need_retry": <true|false>\n'
            "}\n"
            "Rules:\n"
            "- tool_name must equal step.tool_name unless explicit recovery is necessary.\n"
            "- tool_args must satisfy the given tool contract.\n"
            "- Include every required key from the selected tool contract in tool_args.\n"
            "- Do not use empty strings for required path/text fields.\n"
            "- If last_error is non-empty, improve arguments for retry.\n"
            "- Keep arguments minimal and executable.\n"
            "- For axis_tool, prioritize args: axis='y', target_role='min', and non-empty probe_values.\n"
            "- For axis_tool, use tool_contract.axis_context (text + box summaries) to decide axis args.\n"
            "- For axis_tool, do not return runtime path fields unless explicitly requested by contract.\n"
            "- For color_tool, consume mask_path from latest_segment_payload and prefer mode='dominant' by default.\n"
            "- For legend_color_mask_tool, provide selectors via target_colors_rgb and/or target_color_ranges_rgb for keep-each masking."
        )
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
        return [
            ModelMessage(role="system", content=system_prompt),
            ModelMessage(role="user", content=user_prompt),
        ]
