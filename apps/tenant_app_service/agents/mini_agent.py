"""MiniAgent service - Stateless LLM capabilities.

Each method is a self-contained capability that requires AgentRuntimeContext.
Can be called from:
1. Backend services (create context explicitly)
2. Agent workflows (extract context from RunnableConfig)
3. REST API endpoints (create context from user/request data)
"""

from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.common.async_retry import retry_async_with_attempts
from apps.shared.core import TenantAwareService
from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agents.context.derive.extraction_dtos import (
    MemoryExtractionResult,
    MemoryPromptItem,
)
from apps.tenant_app_service.agents.context.derive.rollup_memory_prompt import fit_rollup_memory_prompt
from apps.tenant_app_service.agents.domain import AgentRuntimeContext, AgentUserContext
from apps.tenant_app_service.agents.mini import MiniAgentConfig, MiniAgentExecutor, MiniAgentResult
from apps.tenant_app_service.agents.mini.retry_predicates import is_length_limit_error
from apps.tenant_app_service.agents.system_agent_config import get_config_loader
from apps.tenant_app_service.tenant.domain import TenantDomain
from apps.tenant_app_service.tenant.repository import TenantRepository

logger = get_logger(__name__)


class MiniAgentService(TenantAwareService):
    """High-level service for mini-agent operations.

    Design:
    - Black box: users provide data, not prompts
    - Context-aware: requires AgentRuntimeContext for all operations
    - Observable: all calls tracked for accounting and billing
    - Prompt engineering: service builds prompts from business data

    All methods require AgentRuntimeContext as the first parameter after
    business data. Callers are responsible for creating/extracting context.
    """

    def __init__(
        self,
        db: AsyncSession,
        tenant_id: int,
    ):
        """Initialize service.

        Args:
            db: Database session
            tenant_id: Tenant ID for isolation
            executor: Optional custom executor (for testing)
        """
        super().__init__(tenant_id=tenant_id, db_session=db)
        self.db = db
        self.executor = MiniAgentExecutor(db)
        self.logger = logger
        self._tenant_repo = TenantRepository(db)

    async def get_current_tenant(self) -> TenantDomain:
        """Get current tenant domain model.

        Returns:
            TenantDomain for the current tenant_id

        Raises:
            ValueError: If tenant not found
        """
        tenant = await self._tenant_repo.get_by_id(self.tenant_id)
        if not tenant:
            raise ValueError(f"Tenant not found: {self.tenant_id}")
        return tenant

    @classmethod
    def create(cls, db: AsyncSession, tenant_id: int) -> "MiniAgentService":
        """Factory method to create service.

        Args:
            db: Database session
            tenant_id: Tenant ID

        Returns:
            MiniAgentService instance
        """
        return cls(db, tenant_id)

    async def common_llm_call(
        self, agent_name: str, user_prompt: str, thread_id: str = None, session_id: str = None
    ) -> str:
        """Common method to call LLM with given agent name and user prompt.

        Args:
            agent_name: Name of the mini-agent to use
            user_prompt: User prompt text
            thread_id: Optional thread ID
            session_id: Optional session ID

        Returns:
            LLM response content

        Raises:
            ValueError: If LLM call fails
        """
        # Get config from registry (includes agent_id and agent_name)
        loader = get_config_loader()
        mini_config = loader.create_mini_agent_config(agent_name=agent_name)
        runtime_context = await self._create_system_runtime_context(
            config=mini_config,
            thread_id=thread_id,
            session_id=session_id,
        )
        result = await self.executor.execute(config=mini_config, context=runtime_context, user_prompt=user_prompt)
        return result.content

    async def extract_rollup_memory(
        self,
        *,
        thread_id: str,
        previous_playbook_json: str | None,
        aged_out_turns: list[str],
        active_user_memories: list[MemoryPromptItem],
        recompress: bool,
    ) -> tuple[MemoryExtractionResult | None, int]:
        """Thread playbook snapshot + user memory changes from one aged-out turn batch.

        Returns ``(result, turns_included)`` where ``turns_included`` counts a leading prefix of
        ``aged_out_turns`` packed into the prompt (0 when ``aged_out_turns`` was empty).
        """
        if not aged_out_turns:
            return None, 0
        loader = get_config_loader()
        mini_config = loader.create_mini_agent_config(agent_name="RollupMemoryExtractor")
        runtime_context = await self._create_system_runtime_context(config=mini_config, thread_id=thread_id)

        turn_prefix = list(aged_out_turns)
        compress = recompress
        prior_playbook = previous_playbook_json
        memories = list(active_user_memories)

        def _shrink_after_length_limit(_attempt: int) -> None:
            nonlocal turn_prefix, compress
            turn_prefix = turn_prefix[: max(1, len(turn_prefix) // 2)]
            compress = True
            logger.warning(
                "Rollup memory extraction length limit for %s; retry with %s turn(s), recompress=%s",
                thread_id,
                len(turn_prefix),
                compress,
            )

        async def _run_attempt(_attempt: int) -> tuple[MiniAgentResult, int, object]:
            fit = fit_rollup_memory_prompt(
                system_prompt=mini_config.system_prompt,
                response_format=mini_config.response_format,
                previous_playbook_json=prior_playbook,
                aged_out_turns=turn_prefix,
                active_user_memories=memories,
                recompress=compress,
            )
            if fit is None:
                raise RuntimeError("rollup memory prompt fit missing for non-empty aged_out_turns")
            result = await self.executor.execute(
                config=mini_config,
                context=runtime_context,
                user_prompt=fit.text,
            )
            return result, fit.turns_included, fit

        outcome = await retry_async_with_attempts(
            _run_attempt,
            max_attempts=4,
            is_retryable=lambda exc, _attempt: is_length_limit_error(exc),
            before_retry=lambda _exc, attempt: _shrink_after_length_limit(attempt),
            raise_on_exhausted=False,
            exhausted_log=f"Rollup memory extraction thread_id={thread_id} exhausted length-limit retries",
        )
        if outcome is None:
            return None, 0
        result, turns_included, fit = outcome
        if result.structured_data is None:
            logger.warning("Rollup memory extraction returned no structured output for %s", thread_id)
            return None, 0
        parsed = MemoryExtractionResult.model_validate(result.structured_data)
        if not parsed.thread.has_content():
            return None, 0
        before_filter = len(parsed.user_memory_changes)
        parsed.user_memory_changes = [change for change in parsed.user_memory_changes if fit.allows(change)]
        dropped = before_filter - len(parsed.user_memory_changes)
        if dropped:
            logger.info(
                "Rollup memory extraction dropped %s user changes for thread %s (snapshot limits)",
                dropped,
                thread_id,
            )
        return parsed, turns_included

    async def generate_in_run_summary(
        self,
        *,
        thread_id: str,
        run_id: str,
        previous_summary: str | None,
        prefix_text: str,
    ) -> str | None:
        """Summarize older run transcript (before latest tool round) for ``agent_run_summaries``."""
        user_prompt = f"""Summarize the earlier steps of this agent run into an in-run summary so the main model can continue.

Previous in-run summary (merge forward; do not lose facts):
{previous_summary or "(none)"}

Earlier steps (latest tool round is omitted and stays verbatim in the main prompt):
{prefix_text}

Follow the system rules: preserve request, tools, SQL, numbers, errors, and open work; drop raw payloads.
"""
        loader = get_config_loader()
        mini_config = loader.create_mini_agent_config(agent_name="SessionSummarizer")
        runtime_context = await self._create_system_runtime_context(
            config=mini_config,
            thread_id=thread_id,
            session_id=run_id,
        )
        result = await self.executor.execute(config=mini_config, context=runtime_context, user_prompt=user_prompt)
        content = (result.content or "").strip()
        return content or None

    async def generate_table_metadata(
        self,
        table_name: str,
        columns: list[dict],
        sample_data: list[dict] | None = None,
    ) -> dict:
        """Generate metadata for a table schema.

        Args:
            table_name: Name of the table
            columns: List of column dicts with name and type
            context: Runtime context with user, agent, session info (required)
            sample_data: Optional sample rows

        Returns:
            Dict with table_description, column_descriptions, and suggested_tags

        Raises:
            ValueError: If generation fails
        """
        # Build user prompt from business data
        schema_text = f"Table: {table_name}\nColumns:\n"
        for col in columns:
            schema_text += f"  - {col['name']} ({col['type']})\n"

        if sample_data:
            schema_text += "\nSample Data:\n"
            schema_text += str(sample_data)

        user_prompt = f"""Analyze this database table and generate metadata:

{schema_text}

Provide:
1. A concise table description (1-2 sentences)
2. Description for each column
3. Suggested tags for categorization"""

        # Get config from registry (includes agent_id and agent_name)
        loader = get_config_loader()
        mini_config = loader.create_mini_agent_config(agent_name="TableMetadataGenerator")
        runtime_context = await self._create_system_runtime_context(
            config=mini_config,
        )
        result = await self.executor.execute(config=mini_config, context=runtime_context, user_prompt=user_prompt)
        return result.structured_data

    async def classify_content(
        self,
        content: str,
        categories: list[str],
    ) -> dict:
        """Classify content into predefined categories.

        Args:
            content: Content to classify
            categories: List of possible categories

        Returns:
            Dict with category, confidence, and reasoning

        Raises:
            ValueError: If classification fails
        """
        # Build user prompt from business data
        categories_str = ", ".join(categories)
        user_prompt = f"""Classify the following content into one of these categories: {categories_str}

Content:
{content}

Provide:
1. The category name
2. Confidence score (0.0 to 1.0)
3. Brief reasoning"""

        # Get config from registry (includes agent_id and agent_name)
        loader = get_config_loader()
        mini_config = loader.create_mini_agent_config(agent_name="ContentClassifier")
        runtime_context = await self._create_system_runtime_context(
            config=mini_config,
        )
        result = await self.executor.execute(config=mini_config, context=runtime_context, user_prompt=user_prompt)
        return result.structured_data

    async def summarize_tool_output(
        self,
        tool_output: str,
        thread_id: str | None = None,
        session_id: str | None = None,
    ) -> str:
        """Summarize large tool output for context window optimization.

        Args:
            tool_output: The raw tool output to summarize
            thread_id: Optional thread ID for tracking
            session_id: Optional session ID for tracking

        Returns:
            Concise summary of the tool output

        Raises:
            ValueError: If summarization fails
        """
        # Build user prompt with full tool output
        max_output_size = 4000  # ~4k tokens, safe for most models
        if len(tool_output) > max_output_size:
            tool_output_to_send = tool_output[:max_output_size] + "\n\n[... output truncated due to length ...]"
            logger.warning(f"Tool output exceeds {max_output_size} chars, truncating for summarization")
        else:
            tool_output_to_send = tool_output

        user_prompt = f"""Summarize the following tool output concisely, preserving key information and structure.

Output:
{tool_output_to_send}
"""

        # Get config from registry
        loader = get_config_loader()
        mini_config = loader.create_mini_agent_config(agent_name="ToolOutputSummarizer")
        runtime_context = await self._create_system_runtime_context(
            config=mini_config,
            thread_id=thread_id,
            session_id=session_id,
        )
        result = await self.executor.execute(config=mini_config, context=runtime_context, user_prompt=user_prompt)
        return result.content

    async def _create_system_runtime_context(
        self, config: MiniAgentConfig, thread_id: str | None = None, session_id: str | None = None
    ):
        """Create a system-level AgentRuntimeContext for background tasks.

        Args:
            config: MiniAgentConfig with agent details
            session_id: Session ID, optional but will create system session if missing
            thread_id: Thread ID, optional but will create system thread if missing

        Returns:
            AgentRuntimeContext with system user
        """
        from apps.tenant_app_service.agents.context import create_agent_runtime_tenant_context

        tenant = await self.get_current_tenant()
        tenant_ctx = create_agent_runtime_tenant_context(
            tenant_id=tenant.id,
            tenant_name=tenant.name,
            config=tenant.config or {},
        )
        return AgentRuntimeContext(
            tenant=tenant_ctx,
            user=AgentUserContext(
                user_id=0,  # System user
                username="system",
                role="system",
                tenant_id=self.tenant_id,
                tenant_name=tenant_ctx.tenant_name,
            ),
            thread_id=thread_id if thread_id else "system-thread",
            session_id=session_id if session_id else "system-session",
            agent_id=config.agent_id,
            agent_name=config.agent_name,
        )
