"""Tests for apps.shared.infra.sandbox.policy."""

from __future__ import annotations

from apps.shared.infra.sandbox.policy import (
    SANDBOX_ALLOWED_WORKING_DIRS,
    sandbox_working_dir_error,
)


def test_sandbox_working_dir_accepts_allowed_values():
    for wd in SANDBOX_ALLOWED_WORKING_DIRS:
        assert sandbox_working_dir_error(wd) is None
    assert sandbox_working_dir_error("") is None


def test_sandbox_working_dir_rejects_other_paths():
    err = sandbox_working_dir_error("/skills-tenant/html-ppt")
    assert err is not None
    assert "working_dir must be" in err
    assert "cd <directory>" in err
    assert "app_context" in err

    err2 = sandbox_working_dir_error("/workspace/threads/deck")
    assert err2 is not None
    assert "/workspace/threads/deck" in err2