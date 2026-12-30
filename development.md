# FastAPI Project - Development

## Local Development

> [!IMPORTANT]
> New setups use PostgreSQL 19. If you already have an 18 database, keep using its existing container until you [migrate the data](./deployment-docker-compose.md#upgrading-postgresql-18-to-19).

Run FastAPI and Vite on the host. Start PostgreSQL and Mailpit from the repository root with either Docker Compose or rootless Podman.

| Runtime | Start services | Stop services |
| --- | --- | --- |
| Docker Compose | `docker compose up -d --wait db mailpit` | `docker compose stop db mailpit` |
| Podman with a Compose provider | `podman compose up -d --wait db mailpit` | `podman compose stop db mailpit` |

Check the Podman provider with `podman compose version`. If it is missing or lacks `--wait` support, use [standalone Podman](#standalone-podman). Use only one setup at a time because both use the same host ports.

Then, from the `backend` directory, install the dependencies and prepare the database:

```bash
uv sync
uv run bash scripts/prestart.sh
```

Start the FastAPI development server:

```bash
uv run fastapi dev
```

In another terminal, from the project root, install the frontend dependencies and start the Vite development server:

```bash
pnpm install
pnpm dev
```

Now you can open these URLs:

Frontend development server: <http://localhost:5173>

Backend API: <http://localhost:8000>

Automatic interactive API documentation with Swagger UI: <http://localhost:8000/docs>

Mailpit: <http://localhost:8025>

The frontend development server uses the backend at `http://localhost:8000`, as configured in `frontend/.env`.

### Local sessions

The host backend reads the root `.env` followed by the ignored `.env.local`. To use a private development signing key, generate one with `python -c "import secrets; print(secrets.token_urlsafe(48))"` and set `JWT_SECRET_KEY` in `.env.local`. Restart FastAPI and sign in again. Changing this key invalidates existing sessions and reset links. Connector passwords still use `SECRET_KEY`, which is also the fallback signing key.

Check the API at [localhost:8000/health](http://localhost:8000/health). The backend test suite deletes application data during teardown. Use a disposable database for tests to keep local sessions and connections intact.

### Start from Zed

Use **Evil Connectors: Start PostgreSQL** in Zed or run `bash scripts/start-db.sh` to start just the database. **Evil Connectors: Start dev servers** waits for PostgreSQL before launching FastAPI and Vue. Both tasks leave the database running. They reuse the standalone `evil-connectors-db` Podman container when present, otherwise they use Docker Compose or Podman Compose. Run the usual migrations on first setup. Start Mailpit separately for email testing.

After installing dependencies and preparing the database, open the repository root in Zed. Open the command palette, run `task: spawn`, and select **Evil Connectors: Start dev servers**. This runs [the development script](./scripts/dev.sh) with Bash 4.3+ and curl. Open [Vue](http://localhost:5173) or the [FastAPI docs](http://localhost:8000/docs).

Press **Ctrl+C** in the task terminal to stop the servers it started. If the API health check on port 8000 already returns `true`, the task reuses that server and leaves it running. The [project tasks](./.zed/tasks.json) also include **Start FastAPI** and **Start Vue** for separate terminals.

### Frontend Served by FastAPI

Build the frontend from the project root (or from `frontend/`):

```bash
pnpm run build
```

The build is written to `backend/app/frontend` and served by FastAPI at <http://localhost:8000>. Rebuild the frontend after making frontend changes.

## Standalone Podman

These commands use rootless Podman and the repository's local development defaults. Run them once to create the containers. If a container already exists, use `podman start` for it and skip its creation command.

```bash
podman run -d --name evil-connectors-db \
  -p 127.0.0.1:5432:5432 \
  -e POSTGRES_DB=app -e POSTGRES_PASSWORD=changethis \
  -v evil-connectors-pgdata:/var/lib/postgresql \
  docker.io/library/postgres:19-alpine

podman run -d --name evil-connectors-mailpit \
  -p 127.0.0.1:1025:1025 -p 127.0.0.1:8025:8025 \
  docker.io/axllent/mailpit:latest
```

Wait for PostgreSQL to accept connections before running migrations.

```bash
podman exec evil-connectors-db pg_isready -h 127.0.0.1 -U postgres -d app
```

If PostgreSQL is still starting, repeat the check. Open [Mailpit](http://localhost:8025) to view local email. Continue with the [quick start](./README.md#quick-start) at `pnpm install` or follow [local development](#local-development) for live reload.

Stop and restart the same containers between sessions. The named volume keeps the application database across restarts. SQLite and DuckDB files remain in the [backend's storage directory](./docs/access.md#file-storage) on the host.

```bash
podman stop evil-connectors-db evil-connectors-mailpit
podman start evil-connectors-db evil-connectors-mailpit
```

## Full Stack with Docker Compose

To run the backend and built frontend in Docker Compose:

```bash
docker compose run --rm backend bash scripts/prestart.sh
docker compose watch
```

Now you can open these URLs:

Application, with the frontend and API served by FastAPI: <http://localhost:8000>

Automatic interactive API documentation with Swagger UI: <http://localhost:8000/docs>

Adminer, database web administration: <http://localhost:8080>

Traefik UI, to see how the routes are being handled by the proxy: <http://localhost:8090>

Mailpit: <http://localhost:8025>

Stop a locally running FastAPI server before starting the Compose backend because both use port `8000`.

**Note**: The first time you start the stack, it might take a minute for all the services to be ready. To monitor it, use `docker compose logs`, or `docker compose logs backend` for the backend service.

## Mailpit

[Mailpit](https://mailpit.axllent.org) captures emails sent during local development instead of delivering them. The local backend connects to it at `localhost:1025`, and the Compose backend connects to the `mailpit` service. Captured emails are available at <http://localhost:8025>.

## Docker Compose Files and Environment Variables

The main `compose.yml` file contains the configuration shared by the whole stack. Docker Compose loads it automatically.

The `compose.override.yml` file adds local development settings, such as mounting the source code as a volume. Docker Compose also loads it automatically and applies it on top of `compose.yml`.

The `compose.deploy.yml` file contains the deployment-specific settings, including HTTPS and automatic certificate handling. It is explicitly combined with `compose.yml` when deploying the application.

The backend reads local settings from the `.env` file. Docker Compose also uses it for variable interpolation and passes the settings each container needs.

After changing variables, make sure you restart the stack:

```bash
docker compose watch
```

## The `.env` File

The tracked `.env` file contains local development defaults, passwords, and other configuration. Its hostnames use `localhost` for processes running on your machine. Docker Compose overrides hostnames such as the database and SMTP server with their Compose service names.

Do not store deployment secrets in `.env`. Configure them as described in the [FastAPI Cloud deployment guide](./deployment.md) or the [Docker Compose deployment guide](./deployment-docker-compose.md).

## Pre-commit Hooks and Code Linting

The project uses [prek](https://prek.j178.dev/), a modern alternative to [pre-commit](https://pre-commit.com/), for code linting and formatting.

You can find a file `.pre-commit-config.yaml` with configurations at the root of the project.

### Install `prek` to Run Automatically

`prek` is already part of the dependencies of the project.

From the project root, install the Git hook so that `prek` runs automatically before each commit:

```bash
uv run prek install -f
```

The `-f` flag forces the installation, in case there was already a `pre-commit` hook previously installed.

Now whenever you try to commit, for example with:

```bash
git commit
```

`prek` will check and format the code you are about to commit. If it modifies any files, add those files to Git again before committing.

### Run `prek` Manually

You can also run `prek` manually on all files from the project root:

```bash
uv run prek run --all-files
```
