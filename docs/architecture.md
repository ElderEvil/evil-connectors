# Evil Connectors architecture

**Decision** — Adopt a modular monolith with lightweight domain-driven design and a service layer. Slice 2.5 will introduce these boundaries incrementally. The paths below describe the target layout.

## Why this fits

The SQL console, API keys, AI tools and pipelines need consistent access checks and execution rules. One application lets them call the same Python services directly. Modules keep each feature's rules and persistence together while we retain a single FastAPI deployment, PostgreSQL application database and Alembic migration history.

## Backend boundaries

Organize business capabilities under `backend/app/modules/<feature>/`. Start with `connectors` and `execution`. Introduce identity, permissions, API keys, audit, AI and pipeline modules as their functionality moves or arrives. Create files only when they have a responsibility.

| File or directory | Responsibility |
| --- | --- |
| `routes.py` | Validate HTTP input, resolve dependencies, call a service and return public schemas. |
| `schemas.py` | Define request, response and internal data contracts. Exclude credentials from public responses. |
| `models.py` | Define SQLModel entities and domain invariants. |
| `service.py` | Coordinate use cases, enforce policies and own application database transactions. |
| `repository.py` | Query and persist the module's application data. Flush when needed and leave commits to the service. |
| `policies.py` | Express reusable authorization decisions and restrictions. |
| `adapters/` | Implement external integrations behind protocols such as `SourceAdapter`. |

Call other modules through their services. Keep infrastructure such as settings, database setup and encryption in `app/core/`. Reserve `app/shared/` for genuinely shared contracts such as the authenticated principal. Wire ordinary constructor dependencies with FastAPI dependencies at the HTTP boundary. Translate domain exceptions centrally into HTTP responses.

Prefer concrete services and repositories. Add protocols where implementations vary. Defer generic base classes, a dependency injection framework, an event bus and CQRS until a specific use case warrants them.

## One SQL execution path

Every caller submits a trusted principal, connector ID, statement, execution mode and applicable result limit to the execution service. HTTP authentication derives the principal from verified credentials. Background jobs and AI tools carry the identity and permissions of the actor they represent.

1. Resolve connector access through the connector service. Check the requested operation against the principal's permissions before opening a source connection.
2. Enforce single-statement validation and result limits. Keep `/query` read-only and require explicit write mode for `/execute`. A caller's mode selection cannot grant permission.
3. Use the connector service to resolve credentials and select the registered adapter. Keep source-specific SQL, read-only enforcement and transaction handling in the adapter.
4. Return a bounded result. When auditing is introduced, record outcomes here so all callers receive the same coverage.

The source database and application database have separate transactions. Rolling back an application transaction cannot undo a committed source write. Never retry a write solely because recording its outcome failed.

## Frontend boundaries

Group feature pages, components, composables and TanStack Query definitions under `frontend/src/features/<feature>/`. Start with `connections` for connector management and `workspace` for catalog browsing and SQL. Keep the router and authentication wiring at application scope, shared UI primitives in `src/components/ui/` and the generated SDK in `src/client/`.

Use TanStack Query for server state and Vue composables for feature-local state. Invalidate affected catalog and row queries after successful writes. Keep authorization in the backend even when the UI hides unavailable actions.

## Slice 2.5 migration and verification

- Extract connector persistence and use cases from `app/api/routes/connectors.py`. Separate entities and schemas currently in `app/models.py`. Keep table registration visible to Alembic.
- Introduce the principal and execution service using existing ownership rules. Route both SQL endpoints through it. Keep optional AI imports gated.
- Move connector adapters and Vue features incrementally. Update imports, tests and the current paths in `AGENTS.md` with each move.
- Preserve the database schema, OpenAPI contracts, URLs and UI behavior. Add service tests for denied access before adapter invocation, execution mode and row limits. Run the backend suite, frontend checks, build and connector Playwright tests.

Expanded permissions, API keys and filesystem restrictions belong to Slice 3. Execution history and auditing, AI chat and pipelines follow in later slices.
