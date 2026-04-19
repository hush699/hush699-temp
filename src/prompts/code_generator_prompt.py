"""Prompt construction for the code generator module."""

from __future__ import annotations

from src.schemas.core import GenerationRequest
from src.schemas.model import ImageContentPart, ModelMessage, TextContentPart


class CodeGeneratorPromptBuilder:
    """Build structured prompts for initial chart code generation."""

    def build_messages(
        self,
        request: GenerationRequest,
        image_data_url: str,
    ) -> list[ModelMessage]:
        """Build the system and user messages for a code generation request."""
        system_prompt = (
            "You are an expert Python data visualization developer. "
            "Your task is to generate Python code that reproduces the given chart as faithfully as possible. "
            "Infer the underlying data from the chart and recreate the figure with matching plot type, layout, "
            "titles, axis labels, colors, markers, line styles, legends, annotations, and gridlines when present. "
            "The code must be complete, executable, and self-contained. "
            "All data must be hardcoded in the script. "
            "Do not use external files, external variables, or markdown fences. "
            "Prioritize visual fidelity over code elegance. "
            "Return only valid JSON with one key: `generated_code`."
        )
        user_prompt = (
            "Generate Python code to reproduce the chart as accurately as possible. "
            f"The source image filename is `{request.source_png_name}`."
        )
        return [
            ModelMessage(role="system", content=system_prompt),
            ModelMessage(
                role="user",
                content=[
                    TextContentPart(text=user_prompt),
                    TextContentPart(text="Here is the chart image to reproduce."),
                    ImageContentPart(image_url=image_data_url),
                ],
            ),
        ]
