"""Evidence memory storage."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from src.schemas.core import EvidenceItem


@dataclass
class EvidenceMemory:
    """Store verified evidence items independently from repair memory."""

    items: List[EvidenceItem] = field(default_factory=list)

    def add_items(self, items: List[EvidenceItem]) -> None:
        """Append evidence items to memory."""
        self.items.extend(items)

    def read_all(self) -> List[EvidenceItem]:
        """Return a shallow copy of stored evidence items."""
        return list(self.items)
