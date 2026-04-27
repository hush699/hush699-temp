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
            "1. accept_early: use only when the main visual elements (data encodings, colors, axis ranges, and key text) "
            "have no visible differences. Do not require pixel-perfect alignment; ignore antialiasing, font smoothing, "
            "or tiny margin shifts.\n"
            "2. judge_only: use only when issues exist, such as layout disorder, text errors, or abnormal shapes, "
            "but they do not require quantitative evidence from axis or color tools.\n"
            "3. tool_assisted: use when color mapping or numeric axis range has any visible uncertainty and evidence extraction is needed.\n\n"
            "Available evidence types (only these two):\n"
            "1. Axis Evidence: axis start/end range is inconsistent, or displayed values/ticks are wrong.\n"
            "2. Color Evidence: color mapping is inconsistent, and GT color needs to be extracted for repair.\n\n"
            "Strict rules:\n"
            "- Strict color audit: no quantification is needed. If there is any visible suspicion that a color is darker, "
            "lighter, or otherwise different, choose tool_assisted.\n"
            "- Entity granularity to avoid over-splitting:\n"
            "  * Pie charts: each independent segment is one entity.\n"
            "  * Bar charts: each data series is one entity. For Color Evidence, if a legend exists, prefer the legend "
            "marker / legend item that identifies the series because it is the cleanest color target. "
            "Use target_ref like \"upper-right blue legend marker for 'Company A'\"; do not write broad references such as "
            "\"bar series for 'Company A' across the plot\". Refer to a bar inside the plot only when there is no legend "
            "or when a single bar has an abnormal color.\n"
            "  * Line charts: each line series is one entity; do not split into individual points.\n"
            "  * Legends: each legend item and its marker is one entity.\n"
            "- Grounding requirements:\n"
            "  * For Color Evidence, target_ref must include object type/color, readable label or value, and spatial position. "
            "Example: \"upper-right blue pie segment labeled '30.5%'\" or \"red line series for 'Company A' in the center\".\n"
            "  * For Axis Evidence, target_ref must explicitly specify x-axis or y-axis and the visible issue. "
            "Example: \"bottom x-axis range/ticks\" or \"left y-axis start/end range\".\n"
            "- Atomic targets: do not use vague collection words such as \"Each\", \"All\", or \"Every\". "
            "Inspect the image and create one evidence_goals item for each concrete visual entity that has a suspected mismatch.\n"
            "- Unique priorities: when there are multiple evidence_goals, priority must be unique and increase from 1 (1, 2, 3...).\n"
            "- Do not describe low-level operations such as bbox extraction, color picking, or helper-line drawing.\n"
            "- Only decide the route, the suspected failure type, and what evidence is needed.\n\n"
            "Return only valid JSON with the following structure:\n"
            "{\n"
            '  "route": "accept_early" | "judge_only" | "tool_assisted",\n'
            '  "suspected_failure_type": "<short string>",\n'
            '  "reason": "<brief explanation>",\n'
            '  "evidence_goals": [\n'
            "    {\n"
            '      "target_ref": "<specific single target description with position and type>",\n'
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
            "Inspect the generated chart against GT. Create a separate evidence_goals item for every concrete visual "
            "entity with a suspected color or numeric-axis mismatch; do not merge targets. Return the routing decision."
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
