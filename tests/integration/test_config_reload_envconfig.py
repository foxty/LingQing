"""Regression: ``importlib.reload(apps.config)`` must not split ``EnvConfig`` identity."""

from __future__ import annotations

import apps.config
import apps.shared.infra.storage.factory as factory_mod
from apps.shared.infra.storage.factory import get_object_store, reset_object_store_cache
from tests.helpers.config_reload import reload_apps_config_module


def test_reload_apps_config_keeps_factory_envconfig_reference() -> None:
    reload_apps_config_module()
    assert factory_mod.EnvConfig is apps.config.EnvConfig


def test_object_store_data_root_follows_monkeypatch_after_config_reload(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setattr("apps.config.EnvConfig.CHROMA_MODE", "http")
    monkeypatch.setattr("apps.config.EnvConfig.CHROMA_URL", "http://127.0.0.1:8000")
    reload_apps_config_module()

    data_root = str(tmp_path / "patched-data")
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", data_root)
    monkeypatch.setattr("apps.config.EnvConfig.FILE_STORAGE_TYPE", "local")
    reset_object_store_cache()

    store = get_object_store()
    assert factory_mod.EnvConfig is apps.config.EnvConfig
    assert factory_mod.EnvConfig.DATA_ROOT_PATH == data_root
    assert store._data_root == data_root