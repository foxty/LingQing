"""Legacy chart cleanup task is retired (no static/charts deletion)."""

from apps.shared.tasks.system.jobs.cleanup import cleanup_old_charts


def test_cleanup_old_charts_is_noop() -> None:
    result = cleanup_old_charts(24, task_context={"tenant_id": 1})
    assert result.success is True
    assert result.data.get("skipped") is True
    assert result.data.get("retired") is True
    assert result.data.get("deleted_count") == 0