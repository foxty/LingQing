"""Thread summary aggregate (versioned compression)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from apps.shared.common.domain.base_domain_model import BaseDomainModel
from apps.tenant_app_service.chat.domain.thread.playbook import ThreadOperationalPlaybook


@dataclass
class ThreadSummaryDomain(BaseDomainModel):
    thread_id: str
    tenant_id: int
    version: int
    session_range: dict
    message_range: dict
    session_count: int
    token_count_before: int
    token_count_after: int
    created_at: datetime | None = None
    through_trigger_message_id: str | None = None
    user_learning_through_trigger_message_id: str | None = None
    operational_playbook: ThreadOperationalPlaybook | None = None

    @classmethod
    def create_cumulative(
        cls,
        *,
        thread_id: str,
        tenant_id: int,
        version: int,
        through_trigger_message_id: str,
        user_learning_through_trigger_message_id: str | None = None,
        session_range: dict,
        message_range: dict,
        session_count: int,
        token_count_before: int,
        token_count_after: int,
        operational_playbook: ThreadOperationalPlaybook | None = None,
    ) -> ThreadSummaryDomain:
        return cls(
            thread_id=thread_id,
            tenant_id=tenant_id,
            version=version,
            session_range=session_range,
            message_range=message_range,
            session_count=session_count,
            token_count_before=token_count_before,
            token_count_after=token_count_after,
            through_trigger_message_id=through_trigger_message_id,
            user_learning_through_trigger_message_id=user_learning_through_trigger_message_id,
            operational_playbook=operational_playbook,
        )

    def get_token_savings(self) -> int:
        return self.token_count_before - self.token_count_after

    def get_compression_ratio(self) -> float:
        if self.token_count_before == 0:
            return 0.0
        return self.token_count_after / self.token_count_before

    def format_token_metrics(self) -> str:
        savings = self.get_token_savings()
        ratio_pct = self.get_compression_ratio() * 100
        if savings >= 0:
            return f"saved {savings} tokens ({ratio_pct:.1f}% of input)"
        return f"expanded by {-savings} tokens ({ratio_pct:.1f}% of input)"
