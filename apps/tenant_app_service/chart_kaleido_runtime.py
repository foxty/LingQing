"""Warm Kaleido Chrome pool for Plotly static exports (per Uvicorn worker process)."""

from __future__ import annotations

from apps.config import EnvConfig
from apps.shared.infra.logging import get_logger

logger = get_logger(__name__)

_sync_server_started = False


def start_chart_kaleido_sync_server() -> None:
    """Start Kaleido's persistent sync server once per process (see Kaleido v1+ docs)."""
    global _sync_server_started
    if not EnvConfig.KALEIDO_SYNC_SERVER_ENABLED:
        logger.info("Kaleido sync server disabled (KALEIDO_SYNC_SERVER_ENABLED=false)")
        return
    if _sync_server_started:
        return

    import kaleido

    n = EnvConfig.KALEIDO_SYNC_SERVER_N
    kaleido.start_sync_server(n=n, silence_warnings=True)
    _sync_server_started = True
    logger.info("Kaleido sync server started (n=%s parallel render slots)", n)


def stop_chart_kaleido_sync_server() -> None:
    """Release Kaleido Chrome when the API worker shuts down."""
    global _sync_server_started
    if not _sync_server_started:
        return

    import kaleido

    kaleido.stop_sync_server()
    _sync_server_started = False
    logger.info("Kaleido sync server stopped")


def reset_chart_kaleido_runtime_for_tests() -> None:
    """Reset module state between unit tests (does not touch a live Kaleido server)."""
    global _sync_server_started
    _sync_server_started = False
