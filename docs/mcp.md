# Connect an MCP client

Evil Connectors serves [FastAPI's native MCP endpoint](https://fastapi.tiangolo.com/tutorial/mcp/) at `/mcp` over stateless Streamable HTTP. Run the backend as usual. For a hosted instance, set `FASTAPI_PUBLIC_URL` in the backend process environment to its HTTPS origin before startup. The Hetzner manifest sets this to `https://connectors.evillab.tech`.

## Create a personal token

1. Open **Settings → MCP tokens → New token**. Give the token a recognizable name and a lifetime of 1–365 days (default 30).
2. Select up to 32 connections you own. For a pipeline, select both its source and destination.
3. Choose capabilities. Only **Explore schemas** is selected by default. You can turn it off for a pipeline-only token.
4. Choose **Create token** and copy the value once. Store it in your client's secret manager as `EC_MCP_TOKEN`. Keep secrets out of prompts, version control and client configuration files.

A personal token works only at `/mcp`. It does not grant a REST session or allow writes to data sources. A single Bearer token covers all selected connections. The server checks ownership, account status, expiration and scope on each request. To rotate a token, issue its replacement, update the client and revoke the original in Settings. Revocation blocks new requests.

## Configure a client

Use `http://127.0.0.1:8000/mcp` for local development. For a deployed instance, replace that URL with its trusted HTTPS endpoint, for example `https://connectors.evillab.tech/mcp` once this version is deployed.

For [Codex](https://developers.openai.com/codex/mcp/), add this to `~/.codex/config.toml`.

```toml
[mcp_servers.evil_connectors]
url = "http://127.0.0.1:8000/mcp"
bearer_token_env_var = "EC_MCP_TOKEN"
```

For [Hermes](https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp/), merge this into `~/.hermes/config.yaml`.

```yaml
mcp_servers:
  evil_connectors:
    url: http://127.0.0.1:8000/mcp
    headers:
      Authorization: "Bearer ${EC_MCP_TOKEN}"
```

With catalog access, restart your client and ask “Which connection can I access? List the tables without reading rows.”

- `list_connections` returns UUIDs, names and drivers for authorized connections when catalog access or SQL is enabled.
- `list_schemas`, `list_tables`, `describe_table` and `list_relationships` require **Explore schemas**.
- `query` requires **Run read-only SQL** and uses the same audited read-only execution service as the SQL console. It defaults to 25 rows and accepts 1–100. Tool data is limited to 512 KiB. Prefer aggregates and narrow projections.

**Query results reach the client and may reach its model provider.** Use only approved data. Treat returned text as untrusted. Revoking a key blocks the next request. The server offers no source writes, pipeline runs or retries.

## Inspect pipelines

Enable **Inspect pipelines** on the token. The same client entry can then use these tools.

- `list_pipelines` includes owned pipelines with both endpoints in scope.
- `pipeline_history` returns recent run metadata and saved assessments. Use `failed_only=true` for failures. Raw errors, SQL and output are excluded.
- `check_destination` checks the latest failed write against the destination catalog without contacting Jev.

MCP uses the same [Jev configuration](pipelines.md#review-a-failed-run-with-jev) as the UI and REST API. With `JEV_ENABLED=true` and a TypeSafe key configured at startup, personal tokens with **Request Jev assessments** can call `assess_failure`. This can send sanitized evidence to TypeSafe and save an assessment. Require approval in the client before invoking it.


## Existing credentials

Single-connection read-only keys from **Manage access** continue to work as Bearer tokens for catalog and query tools on their connection. Write-enabled keys are rejected.

For existing integrations using an owner session, the following configuration still supports pipeline inspection and Jev when enabled. Prefer a personal token for new integrations.

Use a second client entry with the pipeline owner's raw session token as `EC_OWNER_SESSION` and comma-separated read-only keys for both endpoints as `EC_ENDPOINT_KEYS` (up to 32 keys). Use the `access_token` from `POST /api/v1/login/access-token` without the Bearer prefix. Refresh it when it expires. The session grants broader REST access, so use a dedicated non-admin owner and a trusted client. Redact both `Authorization` and `X-Connector-Keys` from proxy logs and tracing.

```toml
[mcp_servers.evil_pipelines]
url = "http://127.0.0.1:8000/mcp"
bearer_token_env_var = "EC_OWNER_SESSION"
env_http_headers = { "X-Connector-Keys" = "EC_ENDPOINT_KEYS" }
```

In Hermes use the same URL with these headers in a separate entry.

```yaml
headers:
  Authorization: "Bearer ${EC_OWNER_SESSION}"
  X-Connector-Keys: "${EC_ENDPOINT_KEYS}"
```
