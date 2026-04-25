"""Prompt builder for axis confirmation model calls."""

from __future__ import annotations

import json
from typing import Any


class AxisConfirmPromptBuilder:
    """Build system/user prompt text for axis range confirmation."""

    def build_system_prompt(self) -> str:
        """Return system prompt for axis confirmation."""
        return (
            "You are an axis-range confirmation assistant for chart repair. "
            "Return strict JSON with keys: confirmed_axis_min (number), confirmed_axis_max (number), notes (short string). "
            "Infer final code-usable axis range from guided axis image + numeric hints. "
            "Ensure confirmed_axis_min < confirmed_axis_max."
        )

    def build_user_payload(
        self,
        *,
        target_description: str,
        axis_payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Build structured user payload for axis confirmation."""
        return {
            "goal": target_description,
            "axis": axis_payload.get("axis", "y"),
            "visible_ticks": axis_payload.get("visible_ticks", []),
            "probe_points": axis_payload.get("probe_points", []),
        }

    def build_user_text(self, payload: dict[str, Any]) -> str:
        """Render user payload into final user text."""
        return (
            "Confirm the numeric value of axis start point and axis end point from the guided image.\n"
            "Field hints:\n"
            "- goal: the target you should satisfy.\n"
            "- axis: which axis to confirm (x or y).\n"
            "- visible_ticks: currently visible tick values (reference only).\n"
            "- probe_points: values where horizontal/vertical guide lines were drawn to help your boundary judgement.\n"
            f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
        )
