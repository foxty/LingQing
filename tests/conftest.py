"""Pytest configuration for testing strategy.

This file configures pytest to properly handle:
- Unit tests (fast, no external dependencies)
- Integration tests (slower, require running server)
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict

import pytest

# Add project root to Python path for imports
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Set up test environment variables BEFORE any module imports
# This is critical for apps.config which is imported by many modules
_temp_dir = tempfile.mkdtemp()
os.environ["DATA_ROOT_PATH"] = _temp_dir
os.environ["TENANT_APP_DB_USER"] = "test_user"
os.environ["TENANT_APP_DB_PASSWORD"] = "test_password"
os.environ["TENANT_APP_DB_NAME"] = "test_db"
os.environ["TENANT_APP_DB_HOST"] = "localhost"
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["LANGGRAPH_CHECKPOINTER_MEMORY"] = "true"
# Isolate from developer .env.local (may set CHROMA_MODE=http without CHROMA_URL).
os.environ["CHROMA_MODE"] = "embedded"
os.environ.pop("CHROMA_URL", None)


def _isolate_parser_env() -> None:
    from apps.shared.document.types import DEFAULT_DOCUMENT_PARSER

    os.environ["DOCUMENT_PARSER"] = DEFAULT_DOCUMENT_PARSER
    os.environ.setdefault("DOCLING_SERVICE_URL", "http://docling.test")
    os.environ.pop("DOCLING_API_KEY", None)
    os.environ.pop("DOCLING_DO_OCR", None)
    os.environ.pop("MINERU_SERVICE_URL", None)


_isolate_parser_env()

def pytest_configure(config):
    """Configure pytest markers and options."""
    _isolate_parser_env()
    config.addinivalue_line("filterwarnings", "ignore::sqlalchemy.exc.SADeprecationWarning")
    config.addinivalue_line(
        "filterwarnings",
        "ignore::UserWarning:apps.tenant_app_service.agents.agent_base",
    )
    config.addinivalue_line("markers", "unit: marks tests as unit tests (fast, no external dependencies)")
    config.addinivalue_line("markers", "integration: marks tests as integration tests (require running server)")
    config.addinivalue_line("markers", "slow: marks tests as slow running")
    config.addinivalue_line(
        "markers",
        "docling: marks tests that require a live Docling service (local dev only; excluded from CI)",
    )


def pytest_collection_modifyitems(config, items):
    """Automatically mark tests based on their location."""
    for item in items:
        # Auto-mark unit tests
        if "tests/unit/" in str(item.fspath):
            item.add_marker(pytest.mark.unit)

        # Auto-mark integration tests
        elif "tests/integration/" in str(item.fspath) or "tests/docling_integration/" in str(item.fspath):
            item.add_marker(pytest.mark.integration)
            item.add_marker(pytest.mark.slow)

        # Mark existing API and utils tests as unit tests
        elif any(path in str(item.fspath) for path in ["tests/api/", "tests/utils/"]):
            item.add_marker(pytest.mark.unit)


# Test discovery patterns
collect_ignore = [
    "tests/conftest.py",
]


@pytest.fixture(scope="session", autouse=True)
def test_environment_setup():
    """Setup test environment based on test type."""
    global _temp_dir

    yield

    # Cleanup temp directory after all tests
    shutil.rmtree(_temp_dir, ignore_errors=True)


# === Shared fixtures for agent tests ===


@pytest.fixture
def agent_stub_config_factory() -> Callable[[int, str, str, str], Dict[str, Any]]:
    """Factory to create a minimal agent YAML-like config dict for tests.

    Returns a function that builds a stub config with a `default` role and no tools.
    """

    def _factory(
        agent_id: int = 1,
        agent_name: str = "Test Agent",
        system_prompt: str = "You are a helpful assistant.",
        model_profile_id: int | None = None,
    ) -> Dict[str, Any]:
        config: Dict[str, Any] = {
            "agent_id": agent_id,
            "name": agent_name,
            "system_prompt": system_prompt,
            "roles": {
                "default": {
                    "system_prompt": system_prompt,
                    "tools": [],
                }
            },
        }
        if model_profile_id is not None:
            config["model_profile_id"] = model_profile_id
        return config

    return _factory


@pytest.fixture
def patch_agent_config_manager() -> Callable[[Dict[str, Any]], None]:
    """No-op kept for older tests that still request this fixture.

    Prefer ``AgentBase(stub)`` / ``AgentConfig(stub)``.
    """

    def _apply(_stub_config: Dict[str, Any]) -> None:
        return None

    return _apply


# === Global agent fixtures ===


@pytest.fixture
def runtime_context():
    """Create test runtime context."""
    from apps.tenant_app_service.agents.domain import (
        AgentRuntimeContext,
        AgentTenantContext,
        AgentUserContext,
    )

    return AgentRuntimeContext(
        tenant=AgentTenantContext(
            tenant_id=1,
            tenant_name="test_tenant",
            config={},
        ),
        user=AgentUserContext(
            user_id=123,
            username="testuser",
            role="admin",
            tenant_id=1,
            tenant_name="test_tenant",
        ),
        agent_id=456,
        agent_name="test_agent",
        thread_id="thread_test_123",
        session_id="session_test_456",
    )


@pytest.fixture
def runnable_config(runtime_context):
    """Create test RunnableConfig with runtime context."""
    from contextlib import asynccontextmanager

    from langchain_core.runnables import RunnableConfig

    from apps.tenant_app_service.agents.ports.tool_hitl import HITL_ACTION_ALLOW, ToolHitlDecision

    class _FakeAgentRunPort:
        """Minimal port stub for tool tests (HITL allow only; no load/persist)."""

        def evaluate_tool_approval(self, tool_config):
            return ToolHitlDecision(action=HITL_ACTION_ALLOW, reason="test")

        async def resolve_tool_hitl_decision(self, tool_config, *, tool_name, tool_args, config):
            return self.evaluate_tool_approval(tool_config)

        async def gate_tool_call(self, **kwargs):
            return None, None

        @asynccontextmanager
        async def hitl_tool_execution_guard(self, proposal_id: str):
            yield

        async def mark_run_awaiting_hitl(self, run_id: str) -> None:
            return None

        async def is_run_cancelled(self, run_id: str) -> bool:
            return False

    return RunnableConfig(
        configurable={
            "thread_id": runtime_context.thread_id,
            "runtime": runtime_context.model_dump(),
            "session_id": runtime_context.session_id,
            "run_id": "00000000-0000-4000-8000-000000000099",
            "agent_run_port": _FakeAgentRunPort(),
        }
    )


@pytest.fixture(autouse=True)
def cleanup_storage():
    """Clean up storage before each test."""
    from apps.tenant_app_service.agents.metrics.agent_metrics_v3_storage import get_storage

    storage = get_storage("memory")
    # Clear any existing data
    if hasattr(storage, "_events"):
        storage._events.clear()
    if hasattr(storage, "_session_to_thread"):
        storage._session_to_thread.clear()
    yield
    # Clean up after test
    if hasattr(storage, "_events"):
        storage._events.clear()
    if hasattr(storage, "_session_to_thread"):
        storage._session_to_thread.clear()
