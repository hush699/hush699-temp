"""Evidence memory storage."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from src.schemas.core import EvidenceItem, ToolExecutionAttempt


@dataclass
class EvidenceMemory:
    """Store verified evidence items independently from repair memory."""

    items: List[EvidenceItem] = field(default_factory=list)
    attempts: List[ToolExecutionAttempt] = field(default_factory=list)
    accepted_attempts: List[ToolExecutionAttempt] = field(default_factory=list)

    def add_items(self, items: List[EvidenceItem]) -> None:
        """Append evidence items to memory."""
        self.items.extend(items)

    def read_all(self) -> List[EvidenceItem]:
        """Return a shallow copy of stored evidence items."""
        return list(self.items)

    def record_attempt(self, attempt: ToolExecutionAttempt) -> None:
        """Record one tool execution attempt in order."""
        self.attempts.append(attempt)
        if attempt.accepted:
            self.accepted_attempts.append(attempt)

    def read_attempts(self) -> List[ToolExecutionAttempt]:
        """Return recorded step attempts."""
        return list(self.attempts)

    def read_accepted_attempts(self) -> List[ToolExecutionAttempt]:
        """Return accepted tool attempts."""
        return list(self.accepted_attempts)
