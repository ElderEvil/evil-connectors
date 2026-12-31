# AGENTS.md

Repository conventions for coding agents.

## Commits and pull requests

Follow the [commit and PR title guide](CONTRIBUTING.md#commit-and-pr-titles). Start with one emoji, a space and a short imperative summary in sentence case, for example `🐛 Redirect stale sessions to login`. Omit the trailing period and leave the PR number to GitHub. Prefer squash merges for a single focused change.

## Design

Read [the desktop-first design rules](docs/design.md) before any frontend change. If a change breaks a rule, name the rule and explain why in the PR.

## Layout

- `backend/` — FastAPI + SQLModel + Postgres app, Python >=3.14, managed by the root `uv` workspace.
- `frontend/` — Vue frontend, managed by the root `pnpm` workspace.
- `packages/` — shared frontend packages (for example Maizzle email templates).
- `uv.lock` / `pnpm-lock.yaml` — lockfiles at the repo root.
- Frontend tooling is Vite+ (`vite-plus`, `vp` CLI; see `pnpm-workspace.yaml` catalog, root `vite.config.ts` for Oxlint/Oxfmt, and `frontend/vite.config.ts` for Vite).
- `.agents/skills/` — agent skills, mirrored in `.claude/skills/`; read the relevant `SKILL.md` before changing that area.

The backend is synced from upstream `fastapi/full-stack-fastapi-template`. The frontend is a Vue port kept in sync with upstream by hand; do not assume upstream frontend code applies verbatim.

## Architecture

Follow [the architecture decision](docs/architecture.md) for feature work. The connector and execution modules follow this layout. Migrate other features incrementally.

- Organize backend features under `backend/app/modules/<feature>/` and Vue features under `frontend/src/features/<feature>/` as they move. Update these paths with each move.
- Keep HTTP concerns in routes, business rules and application transaction boundaries in services, application persistence in repositories and source-specific behavior in adapters.
- Route SQL from the console, API keys, AI tools and pipelines through one execution service. Enforce access and execution mode there for every caller.
- Create modules as needed. Preserve API contracts, database schema and UI behavior during the refactor.

## Project conventions (Evil Connectors)

- Backend uses `evillab-kit` primitives: `BaseUUIDModel` (UUIDv7), `TimeStampMixin` (aware UTC `created_at` / `updated_at` via `UTCDateTime`), `Pagination` as a query model, `MessageResponse`, `RequestIdMiddleware` (exposes `X-Request-ID`).
- Frontend has four colour palettes: **Catppuccin** (default; Mocha dark, Latte light), **Blood**, **Hemo** and **Hetzner**. The active palette is set by `data-theme` on `<html>` (`catppuccin`, `blood`, `hemo`, `hetzner`; absent means Catppuccin) and persisted in localStorage under `evil-connectors-palette`; `vite-ui-theme` holds the light/dark/system mode. Each palette fills the same 26 `--ctp-*` role tokens in `frontend/src/index.css`, and the semantic tokens derive from them, so never redefine semantic tokens per palette. `/styleguide` renders the live palette and UI primitives.
- UI primitives live in `frontend/src/components/ui` and consume only semantic tokens (`bg-background`, `text-foreground`, `bg-primary`, `border-border`, `text-mauve`, …).
- Connector routes, services, repositories, models and schemas live in `backend/app/modules/connectors/`. Keep the table import in `app/models.py` for Alembic. Bind `ExecutionService` in `app/modules/execution/service.py` to a principal through `ConnectorService`. Cover service behavior in `backend/tests/services/`.
- Connector adapters implement `SourceAdapter` in `backend/app/modules/connectors/adapters/`. Use `SQLAdapter` for databases and `ObjectStorageAdapter` for S3. Register each adapter, form and port defaults in `adapters.DRIVERS`. Keep create, edit and test validation together in `connectors/configuration.py`. Share single-statement validation and value conversion through `sql.py`. PostgreSQL uses a 15s statement timeout. SQLite and DuckDB accept a filename only. Resolve it in the connector owner’s directory through `connectors/files.py`. Keep passwords Fernet-encrypted via `app/core/crypto.py` and out of public models.
- Turso uses SQL over HTTP in `connectors/adapters/turso.py` and shares `SQLiteCatalog` with SQLite. Store the database auth token as an encrypted password. Never forward it across redirects or reuse it after a URL change. Run the optional live test with `EC_TEST_TURSO_TOKEN` against disposable libSQL on `127.0.0.1:58080`.
- MongoDB implements `DocumentAdapter`. Keep the read-only collection and find routes in `backend/app/modules/documents/` and the browser in `frontend/src/features/documents/`. Validate filter operators and URI options by allowlist. Keep credentials out of the public URI.
- Redis implements `KeyValueAdapter`. Keep routes in `backend/app/modules/keyvalue/` and the browser in `frontend/src/features/keyvalue/`. Use cursor-based SCAN, preserve binary key identifiers and require write access through `ConnectorService.key_value_for` for expiry changes.
- Object storage routes, bounded previews and DuckDB queries live in `backend/app/modules/storage/`. Route storage SQL through `ExecutionService` and `ConnectorService.query_adapter_for`. Keep storage credentials out of DuckDB. Check object API permissions through `ConnectorService.storage_for` and keep the browser in `frontend/src/features/storage/`. See [object storage](docs/storage.md).
- Kafka and Redpanda share the Kafka adapter. Keep the read-only browser in `frontend/src/features/events/` and its routes in `backend/app/modules/events/`. Authorize with `ConnectorService.events_for`. Assign partitions directly, disable auto-creation and commits, and pass offsets as decimal strings. Live sockets use first-frame session authentication, recheck connector access for every batch and close the consumer on disconnect.
- Dashboard code lives in `backend/app/modules/dashboard/` and `frontend/src/features/dashboard/`. Keep activity personal, apply current connector visibility, and never contact source adapters on dashboard load. Record outcomes in `ExecutionService` after authorization. API keys contribute metadata only.
- Access rules live in `backend/app/modules/permissions/`. Keys are connector-scoped Bearer tokens. Check key scope before owner or admin rights and never expose a key after issuance. See [access rules](docs/access.md).
- Personal MCP tokens live in `backend/app/modules/tokens/`. Keep them exclusive to `/mcp`. Enforce capability and current ownership checks on each request, including both pipeline endpoints. Never expand personal token access with session headers.
- Keep `POST /api/v1/connectors/{id}/query` read-only. The SQL console defaults to **Read-only**. **Read / Write** uses `POST /api/v1/connectors/{id}/execute` for writes and DDL. Bound returned rows and invalidate catalog and row queries after successful execution.
- Connector UI lives in `frontend/src/features/connections/` and `frontend/src/features/workspace/`. Regenerate the typed client with `bash scripts/generate-client.sh` after backend API or driver registry changes. This also refreshes the frontend driver options in `features/connections/drivers.gen.ts`. The frontend excludes the starter Items API.

## Backend

Run backend commands from `backend/`.

```bash
cd backend
uv sync                                  # base install
uv sync --extra ai                       # with the optional Pydantic AI integration
uv run bash scripts/prestart.sh          # migrate/prepare DB (requires Postgres)
uv run fastapi dev                       # dev server on :8000
uv run bash scripts/test.sh              # full test suite (requires Postgres)
env -u PYTHONPATH uv run --extra ai pytest tests/ai -q   # AI tests: no DB, no network, no keys
uv run --extra ai ruff check app tests
uv run --extra ai ruff format app tests
uv run --extra ai ty check app
```

### Optional Pydantic AI integration

- The workspace assistant accepts signed-in users only. Keep its prompt allowlist in `app/modules/connectors/assistant.py` and its tool-free agent in `app/ai/schema.py`. Never send rows, column defaults, connection details or earlier messages. SQL drafts require review in the read-only console.


- The extra stays optional (`[project.optional-dependencies] ai = ["pydantic-ai>=2.84,<3"]`); base installs must import and collect tests without it.
- Enable with `AI_ENABLED=true` in root `.env`; the router and `app.ai` import are gated on `settings.AI_ENABLED` (default `false`).
- `AI_MODEL` defaults to `openai:gpt-6.1-sol`; override it in `.env` with any Pydantic AI model string.
- Provider credentials live in provider environment variables such as `OPENAI_API_KEY`, never in `Settings` fields and never committed to `.env`.
- AI code lives in `app/ai/` (`deps.py`, `agent.py`) and `app/api/routes/ai.py`; tests live in `backend/tests/ai/` and use `TestModel`/`FunctionModel` with zero DB or network.
- Skills: Pydantic AI's bundled coding-agent skills are vendored under `.agents/skills/` (mirrored in `.claude/skills/`), plus the project skill `.agents/skills/pydantic-ai-backend/SKILL.md`. Refresh instructions are in that skill.

## Frontend

Run from the repo root:

```bash
pnpm install                # install workspace dependencies
pnpm dev                    # Vite+ dev server on :5173
pnpm run lint               # Oxlint
pnpm run fmt                # Oxfmt (write)
pnpm run fmt:check          # Oxfmt (check only)
pnpm run check              # format check + lint + typecheck
pnpm run test               # Playwright tests
pnpm run build              # typecheck + build to backend/app/frontend, served by FastAPI
pnpm exec vp toolchain      # show bundled Vite+ tool versions
```

## Environment

- Root `.env` holds local development defaults and is read by the backend from `backend/` via `../.env`.
- Never commit real secrets or API keys; deployment secrets belong in deployment configuration, not `.env`.

## Cross-connector execution

- MySQL and MariaDB share the PyMySQL adapter. ClickHouse uses HTTP or verified HTTPS. Their common catalog interface lives in `connectors/adapters/server.py`.
- The private query library uses the dashboard repository's visibility checks. Load SQL only on demand. Keep saved SQL and pipeline SQL encrypted.
- Route join inputs and transfers through `ExecutionService.snapshot`. Reject incomplete sources. Keep external access and extension loading disabled in the temporary join database.
- Pipelines live in `backend/app/modules/pipelines/`. Check permissions on every run. Reserve SQL runs before source execution, which commits query history. Kafka batches hold the pipeline row lock through the destination upsert. Use `ExecutionService.transfer_events`, read full records and save the next offset only after a successful write. Never commit broker offsets. Bind SQL values separately from validated destination identifiers. Incremental snapshots use `ReadWindow` and a one-row lookahead. Commit a new watermark with the successful run only. Advertise targeted upsert support through `adapters.DRIVERS`. See [worker operations](docs/pipelines.md).

## Live activity and schema exploration

- Keep the WebSocket in `backend/app/modules/execution/live.py` read-only. Authenticate each snapshot and send no SQL, results or credentials. Pipeline phases and worker heartbeats are shared through PostgreSQL.
- Keep foreign key metadata in the SQL adapters. Preserve column order within composite keys. The workspace Schema tab reads catalog metadata only. Use explicit **Browse rows** to open data.
