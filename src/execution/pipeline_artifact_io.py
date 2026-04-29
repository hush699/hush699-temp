"""Utilities for persisting pipeline boundary artifacts."""

from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any


def resolve_pipeline_artifact_path(saved_code_path: str, prefix: str) -> Path:
    """Resolve a named pipeline artifact path next to generated code."""
    code_path = Path(saved_code_path)
    stem = code_path.stem
    png_stem = stem[len("direct_") :] if stem.startswith("direct_") else stem
    return code_path.parent / f"{prefix}_{png_stem}.json"


def save_json_artifact(path: Path, payload: dict[str, Any]) -> None:
    """Persist a JSON artifact with stable formatting."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(_to_jsonable(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _to_jsonable(value: Any) -> Any:
    """Convert dataclass-heavy payloads into JSON-serializable objects."""
    if is_dataclass(value) and not isinstance(value, type):
        return _to_jsonable(asdict(value))
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_jsonable(item) for item in value]
    return value
