# LingQing Development Guide

> **Production deployment** is documented separately: [deploy/guide.md](deploy/guide.md).

## Local setup (first time)

Complete the Python/uv environment before starting services.

### 1. Install uv

macOS (recommended):

```bash
brew install uv
```

Or use the official installer (macOS/Linux):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Verify:

```bash
uv --version
```

### 2. Install and pin Python 3.11

This repo requires Python 3.11 (`.python-version` is pinned to 3.11):

```bash
uv python install 3.11
uv python pin 3.11
python --version
```

### 3. Sync Python dependencies

From the repository root:

```bash
uv sync --all-groups
```

For default dependencies only:

```bash
uv sync
```

#### `uv.lock`

Single root **`uv.lock`** for the uv workspace (root + `apps/*/pyproject.toml`). After any dependency change: `uv lock`, commit the lock with the manifest. Verify with `npm run check:lock` (CI and pre-commit). Use `uv run …` / `.venv` after `uv sync --all-groups`—not global tools.

### 4. Code style (Python and portals)

Lint = rules; format = layout only. Both must pass. Root **`npm run format`** is Python (Ruff) only.

| Stack | Fix before commit | Verify |
| --- | --- | --- |
| Python (`pyproject.toml`, line length 120) | `npm run fix:python` | `npm run check:python` |
| Portals (ESLint + Prettier; see `apps/tenant_app_portal/.prettierrc`) | `npm run fix:portals` | `npm run check:portals` |

**Pre-commit:** `check:lock` → `check:python` → `check:portals`. On failure, run the matching `fix:*` command and re-stage. Hook details: [testing-guide.md](testing-guide.md#ci).

**Editor (VS Code / Cursor):** extensions in `.vscode/extensions.json`; format-on-save via `.vscode/settings.json` (Ruff + `.venv` for Python, Prettier for TS/React).

### 5. Environment file

```bash
cp deploy/env/.env.template .env.local
```

Edit `.env.local` per comments (database, ports, data directories, etc.).

## Two run modes

### Local development (recommended for daily work)

Run code locally with hot reload:

```bash
# Start infrastructure (PostgreSQL, Chroma, Sandbox; initializes DB)
./deploy/scripts/local-stack.sh infra-up

# Run migrations (first time or after schema changes)
npm run migrate-db:ta   # tenant app DB
npm run migrate-db:tm   # tenant manager DB

# Install frontend deps (required once)
cd apps/tenant_app_portal && npm install

# Run full app stack
npm run dev:ta   # frontend, tenant backend, scheduler, sandbox

# Create a tenant
npm run tenant-cli -- create --name "Test" --slug test
```

**Skills symlink (local dev)**

Local dev skips `entrypoint.sh`, so link repo skills into storage (`DATA_ROOT_PATH` from `.env.local`):

```bash
ln -sfn "$(pwd)/config/skills" "$DATA_ROOT_PATH/skills"
```

`npm run dev:ta` runs the same via `npm run link-dev-skills`. Full Docker (`stack-up`) mirrors `config/skills` into `DATA_ROOT/skills` on each tenant-app container start (see `deploy/docker/entrypoint.sh`).

**Benefits:**

- Code changes apply immediately (hot reload)
- Easy debugging
- Good IDE integration

---

### Full Docker stack (integration / E2E)

Complete containerized environment for system integration testing:

```bash
./deploy/scripts/local-stack.sh stack-up
# Optional health check after startup
./deploy/scripts/local-stack.sh smoke
```

**Duration:** 1–3 minutes (first image build takes longer)  
**Suggested flow:** stack-up → smoke → logs

**Benefits:**

- One-command full stack
- Production-like environment
- Minimal local configuration

---

## Access URLs

| Mode | Frontend | API | Database |
| --- | --- | --- | --- |
| **Local dev** | http://localhost:5173 | http://localhost:8000/docs | localhost:5432 |
| **Docker E2E** | http://app-test.example.com:18080 (map in `/etc/hosts` → `127.0.0.1`) | same gateway, path `/api/` | localhost:5433 (host) |

---

## Local test account

Development/default tenant only — **never use in production**:

```
Username: admin@<tenant-slug>   # e.g. admin@test when slug is "test"
Password: admin
```

---

## Common commands

**Local development:**

```bash
npm run test:unit                # unit tests (same as pre-push)
npm run test                     # full Python test suite
uv run pytest tests/unit/ -v     # equivalent to test:unit
```

**Docker stack:**

```bash
./deploy/scripts/local-stack.sh stack-up    # start full Docker stack
./deploy/scripts/local-stack.sh smoke       # smoke checks
./deploy/scripts/local-stack.sh logs        # view logs
./deploy/scripts/local-stack.sh stack-down  # stop services
./deploy/scripts/local-stack.sh infra-up    # infra only (postgres, chroma, sandbox)
./deploy/scripts/local-stack.sh clean       # clean environment

# Create test tenant (requires local psql client)
uv run --env-file .env.local scripts/tenant_cli.py create --name "Name" --slug slug
```

---

## Database

| Item | Value |
| --- | --- |
| Host | localhost:5432 |
| App DB | lq_tenant_app / lq_tenant_app_db_user / (see `.env.local`) |
| Manager DB | lq_tenant_manager / lq_tenant_manager_db_user / (see `.env.local`) |
| Postgres superuser | postgres / postgres_dev_password |

---

## Quick checklist

- [ ] Docker & Docker Compose installed
- [ ] Python 3.11 (required by onnxruntime)
- [ ] uv installed (`uv --version`)
- [ ] PostgreSQL client installed (`psql --version`, for tenant creation)
- [ ] Ports 5432/8000/5173/8002/8090 available
- [ ] `uv sync --all-groups`; `npm run check:python` and `npm run check:portals` pass ([code style](#4-code-style-python-and-portals))
- [ ] `.env.local` configured correctly

---

## Troubleshooting

| Issue | Fix |
| --- | --- |
| Postgres connection failed | `./deploy/scripts/local-stack.sh infra-up` |
| Port in use | `lsof -i :5432` to find the process |
| Missing Python packages | `uv sync --all-groups` |
| Pre-commit style / lock failure | Matching `npm run fix:python` or `fix:portals`; or `uv lock` + stage `uv.lock` |
| Hot reload not working | Ensure files are saved in the editor |
| Docker build timeout | Check network; configure registry mirrors if needed |
| Repeated build failures | `docker system prune -a` then retry |

---

## Docker build issues

**Symptoms:** `DeadlineExceeded`, `dial tcp: i/o timeout`, or image pull failures.

1. Check disk: `docker system df`
2. Clear build cache: `docker builder prune -a`
3. Full reset (destructive): `docker system prune -a`
4. Retry: `./deploy/scripts/local-stack.sh stack-up` or rebuild with `docker compose build --no-cache`

For registry mirrors (some regions), see Docker Engine `registry-mirrors` in [deploy/guide.md → Troubleshooting](deploy/guide.md#docker-registry-pull-slow-or-blocked).

---

## Network issues

**Symptoms:** `dial tcp: i/o timeout` or `failed to resolve source metadata`

**Causes:**

- Unstable network
- Registry mirror needed in some regions
- Docker Hub rate limits

**Manual fix — Docker registry mirrors:**

```json
{
  "registry-mirrors": [
    "https://docker.mirrors.ustc.edu.cn",
    "https://hub-mirror.c.163.com"
  ]
}
```

Apply in Docker Desktop → Settings → Docker Engine (macOS/Windows) or `/etc/docker/daemon.json` (Linux), restart Docker, then:

```bash
./deploy/scripts/local-stack.sh stack-up
```

See [deploy/guide.md → Troubleshooting](deploy/guide.md#troubleshooting) for production deploy issues.

---
