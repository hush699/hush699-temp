"""Configuration loading for runtime components."""

from __future__ import annotations

import os
from pathlib import Path

from src.schemas.model import CodeGeneratorConfig


def load_dotenv_file(env_path: str = ".env") -> None:
    """Load environment variables from a local `.env` file if it exists."""
    path = Path(env_path)
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def load_code_generator_config() -> CodeGeneratorConfig:
    """Load code generator model configuration from environment variables."""
    load_dotenv_file()
    provider = os.getenv("CHARTCRAFT_MODEL_PROVIDER", "openai_compatible")
    model_name = os.getenv("CHARTCRAFT_MODEL_NAME")
    api_key = os.getenv("CHARTCRAFT_MODEL_API_KEY")
    base_url = os.getenv("CHARTCRAFT_MODEL_BASE_URL", "https://api.openai.com/v1")
    timeout_value = os.getenv("CHARTCRAFT_MODEL_TIMEOUT_SECONDS", "60")
    temperature_value = os.getenv("CHARTCRAFT_MODEL_TEMPERATURE", "0.0")

    if not model_name:
        raise ValueError("Missing environment variable: CHARTCRAFT_MODEL_NAME")
    if not api_key:
        raise ValueError("Missing environment variable: CHARTCRAFT_MODEL_API_KEY")

    return CodeGeneratorConfig(
        provider=provider,
        model_name=model_name,
        api_key=api_key,
        base_url=base_url,
        timeout_seconds=int(timeout_value),
        temperature=float(temperature_value),
    )


def load_triage_model_name() -> str:
    """Load triage model name, falling back to the default model name."""
    load_dotenv_file()
    triage_model = os.getenv("CHARTCRAFT_TRIAGE_MODEL_NAME", "").strip()
    if triage_model:
        return triage_model

    default_model = os.getenv("CHARTCRAFT_MODEL_NAME", "").strip()
    if default_model:
        return default_model

    raise ValueError(
        "Missing model name. Set CHARTCRAFT_TRIAGE_MODEL_NAME or CHARTCRAFT_MODEL_NAME."
    )
