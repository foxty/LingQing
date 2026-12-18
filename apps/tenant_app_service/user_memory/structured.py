"""Typed JSON metadata stored on ``user_memories.structured``."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class MemoryReinforcement:
    """Independent confirmations of an existing memory (not prompt re-injection)."""

    confirmation_count: int = 0
    last_confirmed_at: datetime | None = None
    thread_ids: tuple[str, ...] = ()

    @classmethod
    def from_storage(cls, raw: object) -> MemoryReinforcement | None:
        if not isinstance(raw, dict):
            return None
        count = raw.get("confirmation_count", 0)
        if not isinstance(count, int) or count < 0:
            count = 0
        stamp = raw.get("last_confirmed_at")
        last_confirmed: datetime | None = None
        if isinstance(stamp, str):
            try:
                parsed = datetime.fromisoformat(stamp)
                if parsed.tzinfo is not None:
                    last_confirmed = parsed
            except ValueError:
                last_confirmed = None
        thread_ids: tuple[str, ...] = ()
        raw_threads = raw.get("thread_ids")
        if isinstance(raw_threads, list):
            thread_ids = tuple(str(item) for item in raw_threads if isinstance(item, str) and item)
        return cls(confirmation_count=count, last_confirmed_at=last_confirmed, thread_ids=thread_ids)

    def to_storage(self) -> dict[str, object]:
        data: dict[str, object] = {"confirmation_count": self.confirmation_count}
        if self.last_confirmed_at is not None:
            data["last_confirmed_at"] = self.last_confirmed_at.isoformat()
        if self.thread_ids:
            data["thread_ids"] = list(self.thread_ids)
        return data


@dataclass(frozen=True, slots=True)
class UserMemoryStructured:
    reinforcement: MemoryReinforcement | None = None

    @classmethod
    def from_storage(cls, data: dict | None) -> UserMemoryStructured:
        if not data:
            return cls()
        reinforcement = MemoryReinforcement.from_storage(data.get("reinforcement"))
        return cls(reinforcement=reinforcement)

    def to_storage(self) -> dict[str, object] | None:
        if self.reinforcement is None:
            return None
        return {"reinforcement": self.reinforcement.to_storage()}

    @property
    def confirmation_count(self) -> int:
        if self.reinforcement is None:
            return 0
        return self.reinforcement.confirmation_count
