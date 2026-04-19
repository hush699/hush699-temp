"""Structured logging helpers."""

from __future__ import annotations

import logging
from typing import Any


def configure_logging() -> None:
    """Configure the root logger once for the local process."""
    if logging.getLogger().handlers:
        return

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def get_logger(name: str) -> logging.LoggerAdapter:
    """Return a logger adapter that supports structured `extra` fields."""
    configure_logging()
    return logging.LoggerAdapter(logging.getLogger(name), extra={})


def log_kv(logger: logging.LoggerAdapter, message: str, **fields: Any) -> None:
    """Log a message with lightweight structured key-value context."""
    logger.info("%s | %s", message, fields)
