"""Reload ``apps.config`` without breaking ``from apps.config import EnvConfig`` bindings."""

from __future__ import annotations

import importlib
from types import ModuleType


def reload_apps_config_module() -> ModuleType:
    """Reload ``apps.config`` and keep the original ``EnvConfig`` class object.

    ``importlib.reload`` creates a new ``EnvConfig`` class; modules that imported
    it earlier (e.g. ``factory``) would otherwise keep a stale class whose
    attributes diverge from ``apps.config.EnvConfig`` after monkeypatch.
    """
    import apps.config

    stable_env_config = apps.config.EnvConfig
    importlib.reload(apps.config)
    reloaded_env_config = apps.config.EnvConfig

    for name, value in vars(reloaded_env_config).items():
        if name.startswith("_"):
            continue
        setattr(stable_env_config, name, value)

    apps.config.EnvConfig = stable_env_config
    return apps.config