"""Utilities for persisting triage artifacts."""

from __future__ import annotations

import json
from pathlib import Path

from src.schemas.core import InitialTriageResult


def resolve_triage_output_path(saved_code_path: str) -> Path:
    """Resolve the triage artifact path next to a generated code artifact."""
    code_path = Path(saved_code_path)
    output_dir = code_path.parent
    stem = code_path.stem
    if stem.startswith("direct_"):
        png_stem = stem[len("direct_") :]
    else:
        png_stem = stem
    return output_dir / f"triage_{png_stem}.json"


def save_triage_result(path: Path, triage_result: InitialTriageResult) -> None:
    """Persist `InitialTriageResult` as a JSON artifact."""
    payload = {
        "route": triage_result.route,
        "suspected_failure_type": triage_result.suspected_failure_mode,
        "image_mode": triage_result.image_mode,
        "reason": triage_result.reason,
        "evidence_goals": [
            {
                "target_ref": goal.target_ref,
                "evidence_type": goal.evidence_type,
                "reason": goal.reason,
                "priority": goal.priority,
            }
            for goal in triage_result.evidence_goals
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
