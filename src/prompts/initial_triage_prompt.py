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
            "You are the Initial Triage module in a chart-repair pipeline. "
            "Your job is to inspect the current generated chart against the reference chart "
            "and make an early routing decision.\n\n"
            "The comparison image layout is fixed: left panel is GT (reference), right panel is the rendered generated chart.\n\n"
            "You must decide one of the following routes:\n"
            "1. accept_early: the generated chart already appears sufficiently correct and no further inspection is needed.\n"
            "2. judge_only: the chart should go to the Visual Judge directly, without requesting extra evidence.\n"
            "3. tool_assisted: additional evidence is needed before final judging.\n\n"
            "Available evidence types:\n"
            "1. Local Region Evidence\n"
            "- Use for issues localized to a specific chart area.\n"
            "- Best for text overlap, legend/title overlap, annotation occlusion, clipping, and local subplot issues.\n\n"
            "2. Series/Object Evidence\n"
            "- Use for issues concerning a specific plotted series, marker group, bar group, legend item, or chart object.\n"
            "- Best for color consistency, legend binding mismatch, missing series, and marker/line style mismatch.\n\n"
            "3. Scale/Position Evidence\n"
            "- Use for issues concerning numeric or geometric relationships in the chart.\n"
            "- Best for axis scaling, tick alignment, bar height mismatch, point position mismatch, and subplot alignment.\n\n"
            "Rules:\n"
            "- Choose the smallest number of evidence goals necessary.\n"
            "- Prefer one strongly relevant evidence type over multiple weakly relevant ones.\n"
            "- If global judging is sufficient, choose judge_only.\n"
            "- If the chart appears clearly correct, choose accept_early.\n"
            "- For multi-panel charts, if the issue seems local to one subplot, refer to that specific subplot in target_ref.\n"
            "- Do not describe low-level operations such as bbox extraction, color picking, or helper-line drawing.\n"
            "- Only decide the route, the suspected failure type, and what evidence is needed.\n\n"
            "Return only valid JSON with the following structure:\n"
            "{\n"
            '  "route": "accept_early" | "judge_only" | "tool_assisted",\n'
            '  "suspected_failure_type": "<short string>",\n'
            '  "reason": "<brief explanation>",\n'
            '  "evidence_goals": [\n'
            "    {\n"
            '      "target_ref": "<target region / subplot / object>",\n'
            '      "evidence_type": "Local Region Evidence" | "Series/Object Evidence" | "Scale/Position Evidence",\n'
            '      "reason": "<why this evidence is needed>",\n'
            '      "priority": <integer starting from 1>\n'
            "    }\n"
            "  ]\n"
            "}\n\n"
            "If route is accept_early or judge_only, evidence_goals should be an empty list."
        )

        user_prompt = (
            f"Task ID: {request.task_id}\n\n"
            "You are given:\n"
            "- a comparison image where LEFT is GT and RIGHT is rendered generated chart\n"
            "- a short execution summary\n\n"
            f"Execution summary:\n{request.execution_summary}\n\n"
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
