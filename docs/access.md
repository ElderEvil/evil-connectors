# Connection access

Open a connection and choose **Manage access**. Owners and administrators can grant access to an existing account by email. Submit the same email again to change its access level. Select **Remove** and confirm to revoke access.

| Operation | Read-only | Read / Write | Owner or admin |
| --- | --- | --- | --- |
| Browse the catalog, view rows and run queries | Yes | Yes | Yes |
| Execute writes and DDL | No | Yes | Yes |
| Test, edit or delete the connection | No | No | Yes |
| Manage people and API keys | No | No | Yes |

Access applies to the whole connection, including any schemas the source credentials can reach. Changes to a saved connection also affect its shared users and keys. Review access before changing the source. Use a dedicated PostgreSQL role with limited privileges. Restrict backend network access and keep the application database separate from shared sources.

[PostgreSQL row editing](results-grid.md#edit-postgresql-rows) requires write access both to load the editable page and to save it. The same rule applies to connection API keys. Personal MCP tokens cannot use these endpoints. Signed-in history shows counts by operation and never records cell values. API key activity stays metadata-only.

## Coding assistants and API keys

Give the key a descriptive name, choose a lifetime from 1 to 365 days (default 30), and select **Create key**. Copy the token before closing the dialog. The server stores only its digest. Store the token in the client’s secret store. Use HTTPS outside local development.

Send the token in the Bearer header. With `EVIL_CONNECTORS_KEY` set in the environment and `CONNECTOR_ID` copied from **Manage access**, run the following command.

```bash
curl --fail-with-body "http://localhost:8000/api/v1/connectors/$CONNECTOR_ID/query" \
  -H "Authorization: Bearer $EVIL_CONNECTORS_KEY" \
  -H "Content-Type: application/json" \
  -d '{"sql":"SELECT 1","max_rows":10}'
```

Keys only work on their own connection. Use `GET /api/v1/connectors/` to discover it. Read-only keys can browse the catalog and call `/query`. Write-enabled keys can also call `/execute`. A successful write commits immediately.

Choose **Revoke** and confirm to disable a key. Expired and revoked keys return HTTP 401. Insufficient connector permissions return HTTP 403. Revocation applies to new requests and does not cancel work in progress.

## Personal MCP tokens

Use [personal MCP tokens](mcp.md) for assistants that need multiple connections. Signed-in users can list and create their own tokens at `/api/v1/tokens/` and revoke one with `DELETE /api/v1/tokens/{token_id}`. Only the creation response includes the secret. Issuance and revocation are audited per active connection. SQL audit events include the token ID.

Run `uv run alembic upgrade head` from `backend/` before using this version. Downgrading revision `763df9b5eb6c` removes personal tokens and their connection selections. Existing connection keys are unaffected.

## File storage

SQLite and DuckDB use `CONNECTOR_FILE_ROOT/<owner UUID>/<filename>`. The default root is `connector-data` relative to the backend working directory. Set an absolute path to a persistent, backend-only directory for deployments. The included Compose stack mounts the named volume `connector-data` at `/app/backend/connector-data`. Keep it outside the web root and prevent direct writes by other users.

Filenames start with a letter or digit and can include letters, digits, dots, underscores and hyphens. Supported endings are `.sqlite`, `.sqlite3`, `.db` and `.duckdb`. Use unique filenames for separate databases. Connections with the same owner and filename use the same file.

### Upgrading existing connections

1. Back up databases and stop writes. Run `uv run alembic upgrade head` from `backend/`. The migration adds grant and key tables and leaves source files in place.
2. Find the connection’s `owner_id` using `GET /api/v1/connectors/{id}`. Place a consistent database backup in that owner’s directory with permissions for the backend process.
3. Edit the connection to use the filename only. Verify the catalog and expected rows before resuming writes. Testing a missing file can create an empty database.

Deleting a connection leaves its source file intact. Downgrading the migration drops all grants and API keys.

## Dashboard and query history

The dashboard is personal. Other users, including administrators, cannot read your history or saved queries through the app. Losing access to a connection hides its history, pins and saved queries. Restoring access can make them visible again.

The summary links count visible connections (including those shared with you), saved queries you can still open and your pipelines with a next run. The query chart counts successful and failed executions for the current UTC date and the six preceding dates. Hover over a day or use Tab and the left and right arrows to read the exact counts. Recent queries shows up to 50 runs from that window. Each new run prunes that account’s records older than seven days. Inactive accounts keep older records until the next run or **Clear history**. Clearing history resets the totals and leaves pins, last-used times and saved queries in place.

The app encrypts SQL snippets and explicitly saved SQL with the application key. Snippets include up to 160 characters and may include literals. Results and error messages are excluded. Connector API keys contribute execution metadata to the owner’s dashboard without recording SQL text. Keys cannot access the dashboard endpoints.

Storage totals sum the last successful bucket listing per connection for your account. Opening or refreshing the object browser updates that count. The same bucket can count twice if two connections list it.

## MongoDB document access

Each connection targets one database. Use a single host with `mongodb://host:27017/database` or a DNS seed list with `mongodb+srv://cluster.example/database`. Use `tls=true` for remote direct connections. The only supported URI options are `tls=true` and `authSource`. Put credentials in the separate username and password fields since other users with access can see the URI. Re-enter the password when changing the URI or username.

Read grants and scoped keys can call `GET /api/v1/connectors/{id}/mongodb/collections` and `POST /api/v1/connectors/{id}/mongodb/find`. The latter takes a collection, a JSON string in `filter_json`, an offset and a limit from 1 to 50. System collections are excluded. The collection list is limited to 500 entries. Documents are ordered by `_id`. Concurrent changes can shift pages.

Use dotted field paths with scalar equality, `$eq`, `$ne`, `$gt`, `$gte`, `$lt`, `$lte`, `$exists` or `$in` with up to 100 scalar values. Use `{"_id":{"$oid":"507f1f77bcf86cd799439011"}}` for an ObjectId. Filters are limited to 4,096 characters. There is no shell, aggregation or document mutation API.

Documents larger than 64 KiB of BSON are omitted from previews. Extended JSON that exceeds 64 KiB is truncated. Only complete previews can be copied.

## Kafka and Redpanda

Use DNS names or IPv4 addresses with ports. The backend must reach the bootstrap brokers and every advertised broker. Choose verified TLS, TLS with SASL (PLAIN, SCRAM-SHA-256 or SCRAM-SHA-512), or unauthenticated plaintext for a trusted local broker. Keep credentials out of the broker list. Re-enter the password when changing brokers, username or authentication mode.

Anyone with read access, including a scoped API key, can see the topics, messages and group information available to the broker account. Use broker ACLs to limit topic reads and group inspection. Group lookup can fail independently of message reads.

The following GET routes are under `/api/v1/connectors/{id}/kafka`.

| Route | Purpose |
| --- | --- |
| `/topics` | List up to 500 topics and their partition IDs. Names beginning with `__` are excluded. |
| `/messages` | Supply `topic`, `partition`, optional `start` (latest, earliest or a decimal offset) and `limit` (1–50, default 20). Pass `next_offset` as the next start when present. |
| `/groups` | List up to 500 consumer groups. |
| `/lag` | Supply `topic`, `partition` and `group`. Lag is the partition end offset minus the committed offset, floored at zero. A missing commit gives null lag. |

The end offset is exclusive. Latest starts one page of offsets before the end. Compaction and retention can leave gaps. Offsets and lag use decimal strings to preserve 64-bit precision. Previews include up to 1 KiB of key, 16 KiB of value and 20 headers with up to 512 bytes per header value. Binary previews use a `base64:` prefix. A null value is a tombstone.

The browser assigns one partition directly. It never produces records, creates topics, joins groups or commits offsets.

### Live messages

Choose **Live** to follow one partition from its current end. The browser keeps the newest 200 previews in memory. Filtering searches keys, header names and values, and message values without changing the stream. The rate counts previews received over five seconds before filtering. A busy partition can outpace this view.

**Pause** closes the consumer. **Resume** and **Reconnect** request the next offset after the last received batch. If retention has removed that offset, **Start at end** discards the local buffer and follows new arrivals. Switching topics or partitions, leaving Live or reloading the page also clears the buffer and cursor.

The WebSocket at `/api/v1/connectors/{id}/kafka/live` accepts signed-in sessions only. Send the access token as the first text frame and a JSON selection such as `{"topic":"shop.orders","partition":0}` as the second. Include an optional decimal string `offset` to resume. The first response confirms the cursor with an empty message list. Send `next` within 30 seconds after each response to receive another batch of up to 20 previews and a `next_offset`. The server checks access before each response and waits at least half a second between batches. Connector API keys can still browse via HTTP.

## Operator audit trail

Signed-in superusers can read `GET /api/v1/audit/` with optional `connector_id`, `key_id`, `skip` and `limit` filters. Results are newest first. Connector keys and ordinary sessions cannot read the trail. Clearing dashboard history or deleting a connector does not remove audit events.

Grant creation, changes and removal record the acting user, grantee and previous or new write permission. Key issuance and revocation include the key ID and expiry timestamp. Expiration is enforced at authentication time without a separate scheduled event. Permission changes commit together with their audit events.

Authorized SQL executions through `/execute` and key-authenticated calls to `/query` record an attempt before source execution. The actor for a key is the connector owner. Use the key ID to distinguish callers. The request ID is included when it is a UUID. The log excludes SQL, results, errors, key names, secrets and digests. This scope excludes denied requests, pipeline destination writes and non-SQL operations.

A null `success` means the attempt is in progress or its outcome was lost. Check the destination before retrying. A failure to reserve the event prevents execution. A failure to record the outcome after a source commit leaves the attempt unresolved.

Schedule `uv run python -m app.modules.audit.prune` from `backend/` daily with the application database settings. It removes events older than `AUDIT_RETENTION_DAYS` (default 90). Without this job events remain in the database. Archive them separately before pruning if longer retention is needed.

## Kubernetes reports

A Kubernetes connection reads one existing ConfigMap over verified HTTPS. It never runs Prowler, lists resources, reads Secrets or loads kubeconfig. Keep the ConfigMap dedicated to this report. Restrict its readers and exclude sensitive data.

Use **New connection → Kubernetes / Prowler** for an external cluster. Supply the HTTPS URL of a named ConfigMap and a bearer token with only `get` on that name. Saving encrypts the token under the application secret. Changing the URL requires a fresh token. For the [Hetzner deployment](prowler.md), use the projected service account instead.

Store UTF-8 semicolon-delimited CSV in `data["prowler.csv"]`. The limit is 1,048,576 bytes, including header and line endings. Use [Prowler's CSV fields](https://github.com/prowler-cloud/prowler/blob/master/prowler/lib/outputs/csv/csv.py). Include at least one finding, unique headers, a consistent field count and these columns.

| Field | Rule |
| --- | --- |
| PROVIDER | kubernetes |
| ACCOUNT_UID | One nonempty [cluster identifier](https://github.com/prowler-cloud/prowler/blob/master/prowler/lib/outputs/finding.py) across all rows |
| CHECK_ID | Nonempty check identifier |
| CHECK_TITLE | Required column, 1–2,048 characters for failures |
| STATUS | PASS or FAIL |
| RESOURCE_UID | Required column, used with CHECK_ID when FINDING_UID is absent |
| SEVERITY | Required column. Failures accept critical, high, medium, low, info or unknown |

Use a printable cluster identifier that fits the 120-character asset label including the `Kubernetes · ` prefix. Include at most 5,000 failures with unique finding IDs up to 2,048 characters each. Remediation text can contain up to 8,192 characters. A report containing MANUAL rows is rejected as a whole so findings are never silently dropped.

Use a read-only key from **Manage access** for `GET /api/v1/connectors/{connection_id}/prowler`. Supply it in the Authorization Bearer header. The response is uncached `text/csv`. Other ConfigMap entries stay private. Sessions, write keys and keys for other connections cannot download the report. Revocation takes effect on subsequent requests.

| HTTP | Meaning |
| --- | --- |
| 401 | Missing, expired, revoked or invalid key |
| 403 | Wrong scope, write key or session |
| 413 | CSV or upstream response exceeds its bound |
| 502 | Invalid ConfigMap or malformed or mixed-cluster report |
| 503 | Source inaccessible, report ConfigMap not published, or Kubernetes denies access |
