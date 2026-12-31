# Evil Connectors

Evil Connectors is a self-hosted workspace for **PostgreSQL, MySQL, MariaDB, ClickHouse, SQLite, Turso, DuckDB, MongoDB, Kafka / Redpanda, Redis and S3-compatible storage**. Browse schemas, inspect columns and primary keys, page through table rows, and run SQL in your browser. Explore RustFS buckets and preview CSV, JSON and Parquet files.

The console starts in **Read-only** mode. Switch to **Read / Write** to edit data or change a schema. After a successful write, the workspace refreshes the catalog and table data.

> [!IMPORTANT]
> Run Evil Connectors in a trusted environment. Use dedicated source accounts with minimal privileges and restrict which database and storage hosts the backend can reach. The checked-in `.env` contains public development defaults. Override the secrets and passwords before deployment.

## Quick start

You'll need Docker Compose or Podman, [uv](https://docs.astral.sh/uv/), Python 3.14, Node.js 22.18+ or 24.11+, and pnpm 12. The app uses PostgreSQL for accounts and saved connections, even if you only connect to SQLite or DuckDB.

```bash
git clone https://github.com/ElderEvil/evil-connectors.git
cd evil-connectors
```

New setups use PostgreSQL 19. [Upgrading from PostgreSQL 18?](./deployment-docker-compose.md#upgrading-postgresql-18-to-19) Back up and migrate your database first.

Start PostgreSQL and Mailpit with the command for your runtime.

- **Docker** — `docker compose up -d --wait db mailpit`
- **Podman** — `podman compose up -d --wait db mailpit`

If your Podman installation lacks a Compose provider or `--wait` support, follow the [standalone Podman instructions](./development.md#standalone-podman).

Then build and start the app from the repository root.

```bash
pnpm install
pnpm run build

cd backend
uv sync
uv run bash scripts/prestart.sh
uv run fastapi dev
```

Open [Evil Connectors](http://localhost:8000) and sign in with the local defaults `admin@example.com` and `changethis`. The [interactive API docs](http://localhost:8000/docs) run on the same server.

## Navigation and dashboard

Use **Ctrl+K** (**Cmd+K** on Mac) or **Search workspace** to find a connection, table or saved query. Type a table name with its connection or schema to narrow the results. Use the arrow keys and Enter to open a result, or Esc to return. In a workspace, select the connection name to switch sources.

Search checks which connections and saved queries you can access each time it opens. It reads schemas and table names from up to four sources in parallel, with a five-second timeout per request. It names failed sources separately. Successful catalog reads stay in memory for one minute. Use **Refresh catalogs** for changes made outside the app. Typing filters locally, with exact names first, then prefixes, then other matches. Tables win ties with saved queries.

The [SQL editor](docs/sql-editor.md) keeps tabs, write mode and the last result per connection in memory while you browse. New tabs start read-only. Reloading or signing out clears unsaved drafts. Save queries you want to keep.

Open a recent connection, star it for quick access, or choose **SQL console**. **Save query** adds a private favorite that reopens in read-only mode for review. Use **Query library** to search by name or folder, filter by connection, edit SQL, duplicate drafts and organize them into folders. The dashboard links to your connections, saved queries and scheduled pipelines. It shows seven UTC days of query activity, current pipeline status and 24 hours of pipeline runs. Hover over a bar or focus the chart and use the arrow keys for exact counts. Stripes mark failures. Opening the dashboard never probes sources.

**Cross-connector joins** runs two to four read-only source queries and joins their results in a temporary DuckDB database. Use each alias as a table name. Filter each source to 2,000 rows, 256 columns and 8 MiB or less. The join stops if an input is truncated.

History includes the first 160 characters of SQL from your signed-in sessions. Keep secrets out of queries. See [history and privacy](./docs/access.md#dashboard-and-query-history) for retention and API key behavior.

## Try a database connection

Open **Connections → New connection** and choose a driver.

| Driver | Connection details |
| --- | --- |
| ClickHouse | HTTP host, port (default `8123`, or `8443` for verified TLS), database, username and password. Omit SQL `FORMAT` clauses. |
| MySQL / MariaDB | Host, port (default `3306`), database, username and password. Choose `verify-full` for verified TLS. |
| PostgreSQL | Host, port (default `5432`), database, username and password if required. |
| Kafka / Redpanda | Comma-separated bootstrap brokers such as `broker-1:9092,broker-2:9092`. TLS is enabled by default. |
| MongoDB | A database URI such as `mongodb://localhost:27017/shop` or `mongodb+srv://cluster.example/shop`. Enter the username and password separately. |
| Redis | Host, port (default `6379`), database index (default `0`), optional ACL username and password. Choose `verify-full` for verified TLS. |
| Kubernetes / Prowler | HTTPS ConfigMap URL and a bearer token scoped to read that one report. [Connection and import setup](docs/access.md#kubernetes-reports). |
| Turso / libSQL | Database URL such as `libsql://my-db.turso.io` and a database auth token. HTTPS is also supported. For a local libSQL server, use HTTP on `127.0.0.1` or `localhost`. |
| SQLite | A filename such as `evil-demo.sqlite`. |
| DuckDB | A filename such as `evil-demo.duckdb`. |

Choose **Test connection**, then **Create connection**. Testing can create a file in the owner’s database folder. [See storage and upgrade instructions](./docs/access.md#file-storage) for existing files and container mounts. Deleting a saved connection leaves the file intact.

For **Turso**, use the [SQL over HTTP](https://docs.turso.tech/sdk/http/reference) endpoint of a remote database. Enter the token separately from the URL and re-enter it if you change servers. Use a read-only token for browsing. Writes and pipeline destinations need a writable token and app write access.

For **Kafka / Redpanda**, select a topic and partition, then browse the latest messages, start at the earliest retained offset or jump to an offset. Pick a consumer group to see its committed offset and lag. Choose **Live** to follow new messages, filter keys, headers and values, or pause and resume from the last received offset. Both views leave consumer group offsets unchanged. [See authentication and preview limits](docs/access.md#kafka-and-redpanda).

For **MongoDB**, select a collection and use a JSON filter such as `{"customer.city":"Kyiv","status":"paid"}`. The read-only browser shows 20 documents per page in Extended JSON. Direct connections accept `?tls=true&authSource=admin`. Use a database read account. [See supported filters and limits](docs/access.md#mongodb-document-access).

For **Redis**, search with a pattern like `orders:*`. Each page groups keys by prefix. Keep paging if a scan returns no matches and **Next** is available. Select a key to preview a string, hash, list, set, sorted set or stream. Previews show up to 32 rows and 1 KiB per cell. With write access you can set or remove expiry. Redis deletes the key when the countdown ends.

Choose **Schema** in a SQL workspace to inspect columns and follow foreign keys between tables. Switch to **Entire schema** to search all declared relationships in that schema. **Browse rows** opens the selected table.

Open the connection and run this in the **SQL console** to check the connection. This query works on all SQL drivers.

```sql
SELECT 'Hello from Evil Connectors' AS message;
```

The console shows live elapsed time for active queries over WebSocket and accepts one statement at a time. **Read / Write** commits successful changes immediately. The 500-row display limit only affects what you see. A statement can change more rows than it returns.

## Transfer data

In **Pipelines**, choose a read-only query and a writable destination. The default copies a full result into an existing table or a new JSON Lines object in S3. Enable **Incremental reads** to copy up to 1,000 new rows per run using a unique, increasing integer. **Upsert matching rows** updates existing keys on PostgreSQL, SQLite, DuckDB and Turso. See [transfer options](docs/pipelines.md#incremental-reads-and-upserts) for an example.

For **Kafka / Redpanda**, choose a topic and partition, then select an existing PostgreSQL, DuckDB, SQLite or Turso table. **Run now** copies one batch. **Start stream** lets the worker continue from the saved offset. [Prepare the table and review retry behavior](docs/pipelines.md#kafka-and-redpanda-pipelines).

Switch from **List** to **Canvas** to trace transfers from source to destination. Select a pipeline or path to inspect its runs.

Open **Pipelines** for worker health and 24 hours of pipeline activity. Open **History** for per-pipeline charts and expandable run details. For Kafka, **Check lag** compares the saved offset with the broker’s end offset. Use **Retry** after checking for partial writes.

For a failed database write, open **History** and choose **Check destination** to inspect the current table and column names. Optional [TypeSafe Jev triage](docs/pipelines.md#review-a-failed-run-with-jev) suggests what to investigate when the cause remains unclear. It is off by default.

Choose **Run now** for a manual transfer. For recurring transfers, start **Evil Connectors: Start pipeline worker** in Zed or run `uv run python -m app.modules.pipelines.worker` from `backend/`. Enable the schedule on the pipeline. A failed SQL run pauses its schedule. [Operations and recovery](docs/pipelines.md).

## Try RustFS locally

Run `bash scripts/start-rustfs.sh` or **Evil Connectors: Start RustFS** in Zed. The script uses Podman or Docker and prints the path to the local credentials. Create a bucket in the [RustFS console](http://127.0.0.1:9001).

In **New connection → RustFS / S3**, use `http://127.0.0.1:9000`, region `us-east-1` and your storage credentials. Test and save the connection, then open the bucket and upload a CSV. Select the file and choose **Open in SQL** to review and run a read-only DuckDB query. See [object storage](./docs/storage.md) for permissions, limits and API details.

## Sharing and API keys

Open **Manage access** in a connection to share it with another account or issue an expiring API key for a coding assistant. Both default to read-only. Enabling writes allows data and schema changes. See [access levels and an API example](./docs/access.md).

For Codex or Hermes, create a [personal MCP token](./docs/mcp.md) in **Settings → MCP tokens**. Choose which connections and tools the assistant can use.

## Optional schema assistant

Set `AI_ENABLED=true` and `AI_MODEL` in `.env.local`, export your provider key in the shell and start the backend with `uv run --extra ai fastapi dev` from `backend/`. The assistant is off by default.

Sign in, open a connection and select **Assistant**. Choose a table and ask a self-contained question. Each request shares your question, database dialect, schema, table and column metadata with the provider. Keep sensitive values out of the prompt. The assistant has no data access tools. **Review in SQL console** opens a draft in read-only mode. Check the SQL before running it.

## Development

The backend uses FastAPI and SQLModel. The Vue 3 frontend uses TypeScript, TanStack Query and Vite+. For live frontend updates, run `pnpm dev` from the repository root while the API is running, then open [localhost:5173](http://localhost:5173).

Run these checks from the repository root.

```bash
pnpm run check
pnpm run build
(cd backend && uv run pytest tests/services -q)
```

The full backend suite **deletes users, items and connections** from the configured application database during teardown. Use a disposable PostgreSQL database for integration tests.

The optional Pydantic AI assistant is off by default. Its current tools read the signed-in user's profile and items. To enable it, run `AI_ENABLED=true uv run --extra ai fastapi dev` from `backend/` with your provider credentials set in the environment. Keep API keys out of the tracked `.env` file.

[Development guide](./development.md) · [Architecture](./docs/architecture.md) · [Docker Compose deployment](./deployment-docker-compose.md) · [Hetzner k3s](./docs/prowler.md) · [Contributing](./CONTRIBUTING.md)

## License

Original Evil Connectors work is licensed under [MIT + NO CLAUDE (MITNC-1.0)](./LICENSE). Third-party material retains its original terms. The [upstream MIT notice](./LICENSE.upstream) covers the template code from [ElderEvil/fastapi-vue-starter](https://github.com/ElderEvil/fastapi-vue-starter), a Vue port of [fastapi/full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template).

## Appearance

The appearance menu previews four palettes in Light, Dark or System mode. The browser remembers the palette and mode separately. Set `VITE_DEFAULT_PALETTE` at build time to `catppuccin` (default), `blood`, `hemo` or `hetzner`.

[Catppuccin](https://github.com/catppuccin/palette) uses Latte and Mocha ([license](docs/LICENSE.catppuccin)). [Blood and Hemo](https://github.com/kimusan/blood-theme) use custom light variants ([license](docs/LICENSE.blood)).
