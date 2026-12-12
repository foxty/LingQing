"""KALEIDO_SYNC_SERVER_* bounds and chart render concurrency alignment."""

from __future__ import annotations

import pytest

from apps.config import EnvConfig


def test_kaleido_sync_server_n_in_range_passes_validate() -> None:
    EnvConfig.validate()


@pytest.mark.parametrize("invalid_n", [0, -1])
def test_kaleido_sync_server_n_below_one_fails_validate(
    monkeypatch: pytest.MonkeyPatch,
    invalid_n: int,
) -> None:
    monkeypatch.setattr(EnvConfig, "KALEIDO_SYNC_SERVER_N", invalid_n)
    with pytest.raises(ValueError, match="Invalid environment"):
        EnvConfig.validate()
