"""Repair memory storage."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from src.schemas.core import RepairProposal


@dataclass
class RepairMemory:
    """Store repair proposals independently from evidence memory."""

    proposals: List[RepairProposal] = field(default_factory=list)

    def add_proposal(self, proposal: RepairProposal) -> None:
        """Append a repair proposal to memory."""
        self.proposals.append(proposal)

    def read_all(self) -> List[RepairProposal]:
        """Return a shallow copy of stored repair proposals."""
        return list(self.proposals)
