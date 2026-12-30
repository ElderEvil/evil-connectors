# Connection access

Open a connection and choose **Manage access**. Owners and administrators can grant access to an existing account by email. Submit the same email again to change its access level. Select **Remove** and confirm to revoke access.

| Operation | Read-only | Read / Write | Owner or admin |
| --- | --- | --- | --- |
| Browse the catalog, view rows and run queries | Yes | Yes | Yes |
| Execute writes and DDL | No | Yes | Yes |
| Test, edit or delete the connection | No | No | Yes |
| Manage people and API keys | No | No | Yes |

Access applies to the whole connection, including any schemas the source credentials can reach. Changes to a saved connection also affect its shared users and keys. Review access before changing the source. Use a dedicated PostgreSQL role with limited privileges. Restrict backend network access and keep the application database separate from shared sources.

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

## File storage

SQLite and DuckDB use `CONNECTOR_FILE_ROOT/<owner UUID>/<filename>`. The default root is `connector-data` relative to the backend working directory. Set an absolute path to a persistent, backend-only directory for deployments. The included Compose stack mounts the named volume `connector-data` at `/app/backend/connector-data`. Keep it outside the web root and prevent direct writes by other users.

Filenames start with a letter or digit and can include letters, digits, dots, underscores and hyphens. Supported endings are `.sqlite`, `.sqlite3`, `.db` and `.duckdb`. Use unique filenames for separate databases. Connections with the same owner and filename use the same file.

### Upgrading existing connections

1. Back up databases and stop writes. Run `uv run alembic upgrade head` from `backend/`. The migration adds grant and key tables and leaves source files in place.
2. Find the connection’s `owner_id` using `GET /api/v1/connectors/{id}`. Place a consistent database backup in that owner’s directory with permissions for the backend process.
3. Edit the connection to use the filename only. Verify the catalog and expected rows before resuming writes. Testing a missing file can create an empty database.

Deleting a connection leaves its source file intact. Downgrading the migration drops all grants and API keys.
