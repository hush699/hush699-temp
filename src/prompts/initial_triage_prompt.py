"""Prompt construction for the initial triage module."""

from __future__ import annotations

from src.schemas.core import TriageRequest
from src.schemas.model import ImageContentPart, ModelMessage, TextContentPart


class InitialTriagePromptBuilder:
    """Build prompts for the initial triage module."""

    def build_messages(
        self,
        request: TriageRequest,
        image_data_url: str,
    ) -> list[ModelMessage]:
        """Build the triage messages using a comparison image and execution summary."""
        system_prompt = (
            "You are an expert in Python chart generation and chart diagnosis. "
            "Your job is to inspect the generated chart against the reference chart "
            "and make an early routing decision.\n\n"
            "The comparison image layout is fixed: left panel is GT (reference), right panel is the rendered generated chart.\n\n"
            "You must decide one of the following routes:\n"
            "1. accept_early: the generated chart already appears sufficiently correct and no further inspection is needed.\n"
            "2. judge_only: continue to downstream judgement without requesting extra evidence.\n"
            "3. tool_assisted: additional evidence is needed before final judging.\n\n"
            "Available evidence types (only these two):\n"
            "1. Axis Evidence\n"
            "- Use when axis start/end range is inconsistent and displayed values or ticks are wrong.\n"
            "- This should drive axis_tool-based numeric evidence extraction.\n\n"
            "2. Color Evidence\n"
            "- Use when color mapping is inconsistent and GT color needs to be extracted for repair.\n"
            "- This should drive color extraction evidence on GT.\n\n"
            "Rules:\n"
            "- Choose the smallest number of evidence goals necessary.\n"
            "- Prefer one strongly relevant evidence type over multiple weakly relevant ones.\n"
            "- Prioritize Color Evidence when the key mismatch is target color and GT color extraction is needed.\n"
            "- Prioritize Axis Evidence when x/y axis start-end range mismatch causes visible numeric inconsistency.\n"
            "- If the chart appears clearly correct with no major mismatch, choose accept_early.\n"
            "- If issues exist but do not require tool-assisted evidence, choose judge_only.\n"
            "- If Axis Evidence is selected, target_ref must explicitly specify which axis (x or y).\n"
            "- If Color Evidence is selected, target_ref must briefly describe where to extract color on GT (which object/position).\n"
            "- Do not describe low-level operations such as bbox extraction, color picking, or helper-line drawing.\n"
            "- Only decide the route, the suspected failure type, and what evidence is needed.\n\n"
            "Return only valid JSON with the following structure:\n"
            "{\n"
            '  "route": "accept_early" | "judge_only" | "tool_assisted",\n'
            '  "suspected_failure_type": "<short string>",\n'
            '  "reason": "<brief explanation>",\n'
            '  "evidence_goals": [\n'
            "    {\n"
            '      "target_ref": "<axis(x/y) or concise GT color target description>",\n'
            '      "evidence_type": "Axis Evidence" | "Color Evidence",\n'
            '      "reason": "<why this evidence is needed>",\n'
            '      "priority": <integer starting from 1>\n'
            "    }\n"
            "  ]\n"
            "}\n\n"
            "If route is accept_early or judge_only, evidence_goals should be an empty list."
        )

        user_prompt = (
            f"Task ID: {request.task_id}\n\n"
            "You are given a comparison image where LEFT is GT and RIGHT is the rendered generated chart.\n\n"
            "Inspect the generated chart against GT and return the routing decision."
        )

        return [
            ModelMessage(role="system", content=system_prompt),
            ModelMessage(
                role="user",
                content=[
                    TextContentPart(text=user_prompt),
                    ImageContentPart(image_url=image_data_url),
                ],
            ),
        ]
