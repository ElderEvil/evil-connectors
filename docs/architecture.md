# Evil Connectors architecture

**Decision** — Adopt a modular monolith with lightweight domain-driven design and a service layer. Slice 2.5 applies these boundaries to connectors and SQL execution. Other features can migrate incrementally.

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

`ConnectorService` ends its read transaction before handing out a source adapter, so a slow source cannot exhaust the application's connection pool. Commit pending application writes before requesting an adapter. `PipelineService` sets `keep_transaction` because its row locks must survive source calls.

## Frontend boundaries

Group feature pages, components, composables and TanStack Query definitions under `frontend/src/features/<feature>/`. Start with `connections` for connector management and `workspace` for catalog browsing and SQL. Keep the router and authentication wiring at application scope, shared UI primitives in `src/components/ui/` and the generated SDK in `src/client/`.

Use TanStack Query for server state and Vue composables for feature-local state. Invalidate affected catalog and row queries after successful writes. Keep authorization in the backend even when the UI hides unavailable actions.

## Slice 2.5 implementation and verification

- `app/modules/connectors/routes.py` constructs a `Principal` from the authenticated user and binds it to a `ConnectorService`. Its repository handles SQLModel queries. The import in `app/models.py` registers the connector table for Alembic.
- `app/modules/execution/service.py` exposes separate query and statement methods. Their typed requests distinguish read-only and write mode. The service resolves an authorized adapter through the bound connector service and validates SQL before dispatch.
- `frontend/src/features/connections/` owns the list and dialogs. `frontend/src/features/workspace/` owns the console, result grid and catalog queries.
- Check service behavior with `uv run pytest tests/services -q` from `backend/`. Run backend regression tests, frontend checks, the build and connector Playwright tests before merging. Preserve API contracts, schema and UI behavior during moves.

The [permissions module](./access.md) adds shared access, scoped API keys and owner-specific file storage in Slice 3. Execution history and auditing, AI chat and pipelines follow in later slices.


## Live activity

The SQL console and pipeline page use a read-only WebSocket at `/api/v1/live`. The first text frame carries the session token. Each subsequent `next` acknowledges one snapshot and requests another. The server caps the rate at one per second, rechecks session and connector access, and releases the database session before sending. An idle client times out. Reconnecting requests current state and cannot replay an execution.

The server reads shared application tables so API processes and pipeline workers can run separately. The connector feed includes only active session queries, mode and elapsed seconds. Entries left by an interrupted process expire from view after one hour. Pipeline snapshots show up to 100 recent definitions and their current phase. SQL and results stay on HTTP. The pipelines page also refreshes over HTTP every 15 seconds.

The handshake and acknowledgement loop are candidates for evillab-kit if another application needs them. Authorization and progress models belong to Evil Connectors.
