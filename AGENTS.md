# Coding Agent Instructions

**Project:** LingQing — Enterprise AI Agent Platform (LangGraph, FastAPI, React)

**Document map:** [Core Principles](#core-principles) · [Backend](#backend-guidelines) (layers, DB, exceptions, API, [JSON secrets](#integration-json-secrets-enc--decrypt--mask)) · [Frontend](#frontend-guidelines) · [Testing & CI](#testing--ci) · [Testing guide](docs/testing-guide.md) (pyramid, **layer → test type**, commands) · [Common Pitfalls](#common-pitfalls) · [Agent Workflow](#agent-workflow) (final check, git, PR, output, [release notes](#release-notes-agents))

## Core Principles

- **SOLID, KISS, DRY, YAGNI:** Apply at module/class/function level. Favor simplicity, single source of truth, avoid premature generalization.
- **Clean Architecture:** Dependency points inward — Presentation → Application → Domain ← Infrastructure. No circular imports.
- **Domain-Driven Design:** Code names mirror business terms; rich domain models with business rules; repository ports in domain, adapters in infra.
- **Composition over Inheritance:** Prefer factory functions, strategies, explicit parameters over deep hierarchies.
- **Tenant isolation:** Always scope repository/service operations by tenant.
- **Imports:** Absolute `apps.*` only across applications; no relative imports across `apps/`.
- **Logging:** Use `apps.shared.infra.logging.get_logger`; no `print`.
- **Time:** Use timezone-aware UTC (`datetime.now(timezone.utc)`).
- **Execution:** Use `uv run <command>` for Python commands.
- **Docs:** Do NOT create new docs unless explicitly asked.

**Modules:**

- `apps/tenant_app_service`: Backend API (8000)
- `apps/tenant_manager_service`: Control plane (8010)
- `apps/tenant_app_portal`: React frontend (5173)
- `apps/tenant_manager_portal`: Admin frontend (5174)
- `apps/shared`: Shared utilities/models/repos
- `apps/scheduler_service`: Async task scheduler
- `apps/sandbox_service`: Code execution sandbox

## Backend Guidelines

- Runtime: `uv`, local env via `.env.local`. Commands: `uv run --env-file .env.local <script>`, `uv add <pkg>`, `uv run pytest`.
- Lint/format: `ruff check` + `ruff format` via `uv run` / `npm run format` (see [docs/dev-guide.md](docs/dev-guide.md#4-code-style-python-and-portals)).
- Fixtures: check `tests/conftest.py`.

### Layers and models (DDD)

_Inward dependency rule:_ outer layers depend on inner layers; **Domain** depends on nothing outward. **Infrastructure** implements **ports** defined in Domain (DIP).

**Four layers:**

```text
Presentation (routers, ingress)  →  Application  →  Domain  ←  Infrastructure
```

| Layer | Responsibility | Must not |
| --- | --- | --- |
| **Presentation** | HTTP/auth, Slack payloads, SSE response wiring; DTO ↔ domain mapping at the edge | Repositories, domain rules, long-lived `AsyncSession` across LLM/SSE |
| **Application** | **Use cases:** orchestrate domain + persistence + external **ports**; decide transaction boundaries and transport (queues, background tasks) | Domain invariants re-encoded ad hoc; holding one DB session across long I/O |
| **Domain** | Aggregates/entities, value objects, **domain services**, invariants, **repository and external ports** (interfaces) | Frameworks, ORM, HTTP, LangGraph |
| **Infrastructure** | Repository implementations, ORM mapping, LangGraph/Slack/agent adapters, message buses | Business rules, `commit`/`rollback` in repos |

There is **no separate “service layer”** below Application. Classes in **`services.py`** or **`*_service.py`** (e.g. `ThreadRunService`, `ChatTurnService`) are **Application layer** code: session-scoped use cases on a supplied `AsyncSession`. The **`application/`** package is optional folder layout for orchestrators that need more than a single session-scoped service method. Both belong to Application; the split is **organization**, not a different tier.

**Use-case placement (default → `services.py`):**

- Put use cases in **`services.py` / `*_service.py` by default** — one bounded-context concern, one `AsyncSession` per call, coordinate domain + repos/ports; invariants stay in domain.
- Add **`<module>/application/`** only when a use case must own **multiple transaction boundaries** (separate `app_db_session()` steps or explicit commits between steps), **long-running I/O** without holding a request DB session, or a **multi-context workflow** that should not become a god-object service.
- **One transaction** calling multiple services or repos **does not** require `application/` — use a service method, a module-level helper in `services.py`, or the **owning workflow’s** orchestrator in another module (e.g. a chat manager calling `UserMemoryService`).
- **Cross-context** work goes through orchestration or **ports**, not cross-repo table access ([Contexts](#layers-and-models-ddd)).
- Avoid pass-through `*_flow` wrappers that only forward to a single service.

**Dependency direction:** **Presentation → Application → Domain**. Application depends on Domain (and port interfaces). Infrastructure depends on Domain and is wired at the edges (handlers construct repos/adapters with `db`).

- **Application:** see **Use-case placement** above; `application/` = rare orchestrators; `services.py` = default session-scoped use cases.
- **Domain:** aggregates, domain services, port interfaces — no framework types.
- **Infrastructure:** repo adapters (`flush()` only), ORM at boundary, external adapters without business rules.
- **Contexts:** name by capability; cross-context via orchestration or ports, not cross-repo table access.
- **Presentation:** DTO mapping at the edge; call application use cases; let domain exceptions bubble ([Exception handling](#exception-handling)).

Session rules: [Database sessions](#database-sessions). Folder layout: [Backend Module Structure](#backend-module-structure-per-service-module).

**Models (three types — do not mix):**

- _Domain models_ — domain layer; behavior + invariants.
- _DB entity models_ — infrastructure persistence; ORM schema at the repository boundary.
- _DTOs_ — presentation ↔ application boundary; public API contracts ([API contracts](#api-contracts)).

### Database sessions

Session lifecycle is owned by the **Application** entry point — not by repositories or domain.

- **HTTP requests:** inject `AsyncSession = Depends(get_db)`. `get_db` commits on success and rolls back on exception.
- **Background tasks / scripts:** use `async with app_db_session() as db:` — same commit-on-success, rollback-on-error behavior.
- **Repositories:** `flush()` only to persist within the current transaction. Never `commit()` or `rollback()`.
- **Application use cases:** see [Layers](#layers-and-models-ddd) — orchestrators open each `app_db_session()` step; session-scoped use cases run inside the supplied session and do **not** `commit()`/`rollback()` unless the entry-point doc says otherwise.
- **Routers:** do not `rollback()` — the dependency handles errors. Avoid `commit()` before background work; use `<module>/application/` instead of pinning `Depends(get_db)` across long I/O.

**When explicit `commit()` is allowed:**

- In a router/handler **immediately before** `asyncio.create_task(...)`, so the background task's separate `app_db_session()` can read committed state (e.g. Slack event dedupe).
- Inside a standalone `app_db_session()` block when later steps in the **same** block need earlier writes persisted first (rare; document why).
- Do **not** add service-layer commits "just to be safe" — double commits are redundant in production and break savepoint-based integration tests.

### Exception handling

- Domain exceptions (`apps.shared.common.exceptions`) represent business rule violations.
- Use exception chaining (`raise X(...) from e`). Never log stack traces manually; global handler logs with `exc_info=True`.
- Exceptions handled in `apps.shared.core.exception_handlers`; routers should not catch/log again.
- Only catch errors for request parsing or explicit HTTP protocol mapping.

### API contracts

- Treat DTO fields as public contracts; avoid breaking changes without migration.
- Add fields backward-compatibly first (optional/defaulted), then migrate callers.
- Keep response envelopes and error shapes consistent across routers.

### Integration JSON secrets (enc / decrypt / mask)

**Rule:** **persist** with `prepare_*_for_storage`, **runtime** (DB manager / resolver / execute) with `decrypt_*_from_storage`, **GET** with `redact_*` on the **stored** JSON (do not full-decrypt configs for list/detail APIs).

| Blob | Policy module |
| --- | --- |
| Data source `config` | `data_source/config_secrets_policy.py` |
| Connector `auth_config` | `api_connector/auth_config_secrets_policy.py` |
| BYOT `secrets_enc` | `credentials/user_secrets_policy.py` |

Engines and leaf keys: `apps/shared/common/secrets/` (`engines.py`, `integration_secret_keys.py`). PATCH omitting secrets → `merge_config` then `prepare_*` on save.

**User-influenced HTTP outbound:** `apps/shared/infra/egress/` (package + `profile.py` module docstring is the map). Tenant settings live under `apps/shared/tenant/`; connector-specific URL/profile wiring under `apps/shared/external_systems/api_connector/`. New call paths → `OutboundHttpProfile` + `outbound_http_request` from that package. Not SQL drivers or in-cluster service RPC.

**Backend Module Structure (per service module):**

Prefer a flat, file-per-layer layout; default use cases to `services.py`; add `application/` only per [Use-case placement](#layers-and-models-ddd); promote a file to a package only when unwieldy (>~1000 LOC or several cohesive concerns).

<module>/
├── **init**.py
├── router.py # Presentation: DTO mapping; calls services.py and/or application/ orchestrators
├── application/ # Application (optional): multi-session / long-I/O orchestrators
├── services.py # Application (default): session-scoped use cases (one transaction per call)
├── domain.py # Domain: entities, aggregates, domain services, port interfaces
├── repository.py # Infrastructure: persistence adapters (+ ORM models at boundary)
└── dtos.py # Presentation/application API contracts (Pydantic)

## Frontend Guidelines

- Monorepo, npm, node 24, and React.
- Lint/format: ESLint + Prettier (`npm run check:portals` / `fix:portals`; [dev-guide §4](docs/dev-guide.md#4-code-style-python-and-portals)).
- shadcn/ui, Tailwind, React Query, React Router; path alias `@/...`. **Layering:** Components → Hooks → `lib/*Api.ts`; no raw HTTP in components.
- **i18n:** shared strings in `i18n/locales/`; page bundles via `addResourceBundle` in the component (see `KnowledgeBasePage.tsx`).
- **Tenant portal UI:** follow `apps/tenant_app_portal/DESIGN.md` (layout surfaces, feedback channels, reuse existing `components/`).

## Testing & CI

**Normative:** [docs/testing-guide.md](docs/testing-guide.md) (pyramid, layer → test type, commands, CI). **Agent summary:** domain → unit; multi-session `application/` orchestrators → integration + DB; `services.py` / `*_service.py` → unit + mocked ports (integration when persistence behavior matters); routers/hooks → HTTP/transport boundary. Local: `npm run test:unit`; full backend/integration per guide.

### Test data (all agents)

- Use synthetic generated names and mocks only — never copy production tenant, schema, table, data-source, or customer identifiers into tests.
- Prefer `uuid4()` suffixes or small factories (e.g. `_build_asset_db()`, `test_schema.orders_<id>`) over real paths like `main.gold_*.*`.
- Do not paste conversation snippets, screenshots, or live metadata verbatim into assertions or fixtures.
- Integration tests may seed DB rows, but names must still be synthetic and unique per run.

## Common Pitfalls

_Quick ❌/✅ index. Normative detail lives in [Core Principles](#core-principles), [Backend](#backend-guidelines), and [Frontend](#frontend-guidelines)—do not duplicate rules here when editing._

- ❌ Cross-app relative imports → Use `apps.*` absolute.
- ❌ Raw HTTP in hooks/components → Use `lib/*Api.ts`.
- ❌ Type duplication → Single source in `lib/`.
- ❌ `print` or ad-hoc logging → Use structured logger.
- ❌ Secrets in code → Use `EnvConfig` in `apps/config.py`.
- ❌ Ad-hoc `FieldCipher` / leaf key sets → Use owning `*_secrets_policy.py` + [JSON secrets](#integration-json-secrets-enc--decrypt--mask).
- ❌ Decrypt on GET adapters → Redact stored ciphertext; decrypt only on runtime paths.
- ❌ Missing tenant isolation in queries.
- ❌ Production names in tests → Use `uuid`/factories with generic prefixes (`test_*`).

## Dev Commands

```bash
# tenant app stack
npm run dev:ta
# tenant manager stack
npm run dev:tm

# DB migrations
npm run migrate-db:ta
npm run migrate-db:tm
```

## Agent Workflow

_Process, mandatory pre-done review, git/PR (only when asked), and reply format._

- Clarify inputs when requirements incomplete. Minimal diffs; targeted edits.
- Create TODO plan for multi-step tasks; give brief updates.
- **Before finishing any task that changes code** (and again before a user-requested commit), run the **Final check** below. Fix violations in scope; call out gaps explicitly if the user did not ask to fix them.
- **Security (all code):** env secrets via `EnvConfig`; integration JSON via [JSON secrets](#integration-json-secrets-enc--decrypt--mask); tenant isolation; least privilege and redacted logs — [Common Pitfalls](#common-pitfalls).

### Release notes (agents)

When asked to draft or update release notes:

- **One file per target tag:** `docs/release-notes/vX.Y.Z.md` only (e.g. `v0.2.0.md`). The user must name the semver (or confirm it); if unclear, ask before editing.
- **Never** add or edit `docs/release-notes/UNRELEASED.md` — do not create duplicate drafts alongside `vX.Y.Z.md`.
- **Title:** first lines must include the exact tag string (e.g. `# LingQing v0.2.0`) so the filename and content match.
- **Shape:** follow `docs/release-notes/_TEMPLATE.md` (Highlights, Added/Fixed/Changed, Upgrade notes). Group changes from `git log <latest-shipped-v-tag>..HEAD --no-merges` when helpful; use PR refs `(#N)` only.
- Do not change frozen `docs/release-notes/v*.md` for **older** shipped tags unless the user asks. After a version ships, start the **next** release as a new `vX.Y.Z.md`, not `UNRELEASED.md`.

### Final check (required)

_Review the diff against sections above — not style preferences. Check each box; if a box fails, fix or call out the gap in your reply._

**Design & architecture**

- [ ] **Layers & dependency rule** — [Layers and models](#layers-and-models-ddd): presentation → application → domain ← infrastructure; no inward imports of frameworks or UI transport into domain.
- [ ] **Tenant isolation** — [Core Principles](#core-principles) / repos: tenant-scoped reads and writes where applicable.
- [ ] **Database sessions** — [Database sessions](#database-sessions): no pinning `Depends(get_db)` for streaming/long waits; repos `flush()` only; commits only where this doc allows.
- [ ] **Exceptions** — [Exception handling](#exception-handling): domain exceptions bubble; no router catch-and-log; chain with `from e`.
- [ ] **API contracts** — [API contracts](#api-contracts): backward-compatible DTO/event fields or explicit versioning.
- [ ] **JSON secrets** — [Integration JSON secrets](#integration-json-secrets-enc--decrypt--mask): encrypt at persist, decrypt at runtime, mask on GET (stored JSON).
- [ ] **Frontend** — [Frontend Guidelines](#frontend-guidelines) + `DESIGN.md`: Components → Hooks → `lib/*Api.ts`; one feedback channel per event.
- [ ] **Imports, logging, env secrets** — [Core Principles](#core-principles) + [Common Pitfalls](#common-pitfalls): `apps.*`, `get_logger`, no hardcoded secrets.
- [ ] **Scope** — [Core Principles](#core-principles): minimal diff; KISS / YAGNI (no drive-by refactors).

**Tests**

- [ ] **Coverage** — [Testing guide — by layer](docs/testing-guide.md#where-tests-live-by-architecture-layer): right tier for the code (orchestrator → integration; domain → unit); regression when feasible.
- [ ] **Test data** — [Test data (all agents)](#test-data-all-agents): synthetic only; no production identifiers in fixtures.
- [ ] **Executed** — run pytest/vitest (or lint/typecheck) on touched areas when feasible before claiming done.
- [ ] **Gaps** — if tests skipped, state what is missing and what would cover it.

### Git commits and pull requests (only when the user explicitly asks)

Use [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/#summary) for commit subjects (and PR titles). **Do not** commit, push, or open a PR unless the user explicitly asks for each step. Follow Cursor user rules for git safety, `gh pr create` body shape (Summary / Architecture / Test plan), and hooks.

### Output style

- Concise, code-first. File refs: `path/file.ts#L10-L12`. Commands in fenced blocks. Direct tone.
- When code changed, end with a short **Final check** note: architecture (pass or what was fixed) and tests (added/ran, or explicit gap). Omit for question-only or doc-only replies with no logic impact.
- **Always add _HALO_** at the bottom of each conversation (see [Core Principles](#core-principles)).

---
