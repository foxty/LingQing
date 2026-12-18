"""Outcome counters for automatic user memory promotion."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class MemoryPromotionStats:
    """Counts for one apply_memory_changes call (rollup or test)."""

    proposed: int = 0
    added: int = 0
    superseded: int = 0
    invalidated: int = 0
    reinforced: int = 0
    evicted: int = 0
    skipped: dict[str, int] = field(default_factory=dict)

    @property
    def applied(self) -> int:
        return self.added + self.superseded + self.invalidated + self.reinforced

    def skip(self, reason: str, *, n: int = 1) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + n

    def log_line(self) -> str:
        skip_part = ",".join(f"{k}={v}" for k, v in sorted(self.skipped.items())) if self.skipped else "none"
        return (
            f"proposed={self.proposed} applied={self.applied} "
            f"added={self.added} superseded={self.superseded} invalidated={self.invalidated} "
            f"reinforced={self.reinforced} "
            f"evicted={self.evicted} skipped({skip_part})"
        )
