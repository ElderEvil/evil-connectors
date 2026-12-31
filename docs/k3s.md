# k3s staging contract

For the single-node Hetzner installation use the [full application rollout](prowler.md). It uses one API process to keep login counters consistent and exposes the full app on its own HTTPS origin. The general staging profile below applies to other environments.

Deploy into `evil-connectors-staging` behind restricted ingress. Keep FastAPI Cloud staging available until recovery and cutover checks pass. The cluster operator owns namespace isolation, PostgreSQL, PVC placement, network policy, ingress, TLS, DNS and backups. This document describes the application side.

## One image, four workloads

Build from the repository root with `podman build -f backend/Dockerfile -t evil-connectors:staging .` or the equivalent Docker command. Leave `VITE_API_URL` empty for same-origin HTTP and WebSockets. Pin the same image digest in all workloads. Run commands from the image working directory `/app/backend`.

| Workload | Command | Scheduling |
| --- | --- | --- |
| Preparation Job | `bash scripts/prestart.sh` | Once per release before starting the API and worker. Wait for completion. |
| API Deployment | `fastapi run --workers 4 --port 8000` | Start with one pod. Measure memory, CPU and database connections under load. |
| Pipeline Deployment | `python -m app.modules.pipelines.worker` | Start with one replica. Avoid overlapping old and new workers during upgrades. |
| Audit CronJob | `python -m app.modules.audit.prune` | Daily, with overlapping runs disabled. See [retention](access.md#operator-audit-trail). |

Use a dedicated application PostgreSQL instance. Never offer that database as a user connector. Restrict outbound access to intended sources and required services. Keep the service account token unmounted unless a reviewed integration needs it.

## Environment

Set these consistently across workloads. Use Secrets for credentials.

| Variable | Staging value or requirement |
| --- | --- |
| `PROJECT_NAME` | `Evil Connectors Staging` |
| `FRONTEND_HOST` | Exact HTTPS origin, without a trailing slash |
| `DATABASE_URL` | Psycopg URL for the application database |
| `SECRET_KEY` | Stable encryption secret shared by API and worker. Back it up separately. |
| `JWT_SECRET_KEY` | Independent random signing secret of at least 32 characters |
| `FIRST_SUPERUSER`, `FIRST_SUPERUSER_PASSWORD` | Bootstrap credentials required by settings |
| `PUBLIC_SIGNUP` | `false` to disable self-registration and hide signup links |
| `CONNECTOR_FILE_ROOT` | `/data/connector-data` mounted read-write in API and pipeline pods |
| `AUDIT_RETENTION_DAYS` | `90` by default. Set according to the retention policy. |

Leave `FASTAPI_ENV` unset to exclude development routes. Leave `AI_ENABLED` off. Do not mount a development environment file.

## Storage and probes

Use the same persistent filesystem and compatible UID and GID for both pods. On single-node storage, schedule both on the volume's node. DuckDB operations take an exclusive per-file lock beside the database for up to five seconds of waiting, then hold it until the connection closes. SQLite uses its native locking. All writers must cooperate. Do not use storage that lacks reliable local file locking. Verify on the actual PVC before onboarding users.

Configure API liveness at `GET /health` and readiness at `GET /ready`. Readiness checks access to the application connector table and a temporary write in the configured directory. It cannot prove that the intended PVC is mounted. Inspect the mount and verify persistence separately. Route WebSocket upgrades under `/api/v1/`. Confirm the worker heartbeat in Pipelines. The worker reports every 15 seconds and appears offline after 60 seconds without a heartbeat.

## Acceptance and recovery

1. Confirm unauthenticated registration is denied, authenticated login works and the pipeline WebSocket delivers frames. Check that a regular account cannot read `/api/v1/audit/`.
2. Create scratch SQLite and DuckDB sources. Schedule a transfer and browse the destination during execution. Check committed rows, run history and worker heartbeat. Restart both pods and verify the same files remain accessible.
3. Issue a short-lived scratch key, run a test statement, revoke the key and verify its audit events. Check the retention job logs.
4. Pause schedules, stop the worker and quiesce API writes before taking coordinated PostgreSQL and connector volume backups. Restore into an isolated namespace with the original encryption secret, disabled schedules and no production source access. Verify login, encrypted credential retrieval on a scratch source, file counts and watermarks.
5. Record the tested image digest, migration revision and restore point. Before rollback, check schema compatibility. Restore matching backups when needed. Keep production DNS and traffic unchanged until the operator approves cutover.
