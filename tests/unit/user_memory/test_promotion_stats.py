"""Memory promotion stats helpers."""

from apps.tenant_app_service.user_memory.promotion_stats import MemoryPromotionStats


def test_promotion_stats_log_line_summarizes_counts():
    stats = MemoryPromotionStats(proposed=3, added=1, evicted=1)
    stats.skip("low_confidence", n=2)
    line = stats.log_line()
    assert "proposed=3" in line
    assert "added=1" in line
    assert "evicted=1" in line
    assert "low_confidence=2" in line
    assert stats.applied == 1