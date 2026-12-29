# AGENTS.md

Repository conventions for coding agents.

## Layout

- `backend/` — FastAPI + SQLModel + Postgres app, Python >=3.14, managed by the root `uv` workspace.
- `frontend/` — Vue frontend, managed by the root `pnpm` workspace.
- `packages/` — shared frontend packages (for example React Email components).
- `uv.lock` / `pnpm-lock.yaml` — lockfiles at the repo root.
- Frontend tooling is Vite+ (`vite-plus`, `vp` CLI; see `pnpm-workspace.yaml` catalog, root `vite.config.ts` for Oxlint/Oxfmt, and `frontend/vite.config.ts` for Vite).
- `.agents/skills/` — agent skills, mirrored in `.claude/skills/`; read the relevant `SKILL.md` before changing that area.

The backend is synced from upstream `fastapi/full-stack-fastapi-template`. The frontend is a Vue port kept in sync with upstream by hand; do not assume upstream frontend code applies verbatim.

## Project conventions (Evil Connectors)

- Backend uses `evillab-kit` primitives: `BaseUUIDModel` (UUIDv7), `TimeStampMixin` (aware UTC `created_at` / `updated_at` via `UTCDateTime`), `Pagination` as a query model, `MessageResponse`, `RequestIdMiddleware` (exposes `X-Request-ID`).
- Frontend theme is **Catppuccin Mocha** (default dark; Catppuccin Latte is the light counterpart). Palette and semantic tokens live in `frontend/src/index.css`; `/styleguide` renders the palette and UI primitives.
- UI primitives live in `frontend/src/components/ui` and consume only semantic tokens (`bg-background`, `text-foreground`, `bg-primary`, `border-border`, `text-mauve`, …).
- Connector source adapters live in `backend/app/adapters/` (`SourceAdapter` protocol + registry; PostgreSQL in `postgres.py`). Credentials are Fernet-encrypted via `app/core/crypto.py` and never exposed in public models. Source SQL is read-only: single statement validation, `default_transaction_read_only=on`, 15s statement timeout, bounded rows.
- Connector UI lives in `frontend/src/pages/ConnectionsPage.vue`, `frontend/src/pages/ConnectionWorkspacePage.vue` and `frontend/src/components/connections/`. Regenerate the typed client with `bash scripts/generate-client.sh` after backend API changes.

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
uv run --extra ai mypy app/ai app/api/routes/ai.py
```

### Optional Pydantic AI integration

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
