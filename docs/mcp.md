# Use Evil Connectors from an MCP client

The client starts a local Python process over stdio. It calls an existing Evil Connectors API. No extra port or deployment is required. Install uv and Python 3.14 on the client machine and use a trusted checkout.

## Configure read access

1. Open **Manage access** for each connection and issue a separate expiring read-only key. Copy the UUID from the connection URL.
2. Create a private file outside the checkout. On Linux, run the following once, then edit the file locally.

   ```sh
   mkdir -p ~/.config/evil-connectors
   (umask 077 && touch ~/.config/evil-connectors/keys.json)
   chmod 600 ~/.config/evil-connectors/keys.json
   ```

3. Replace both example UUIDs and values below. Keep only the connections you need (1–32). Never paste real keys into prompts or client configuration.

   ```json
   {
     "11111111-1111-4111-8111-111111111111": "ec_REPLACE_WITH_SOURCE_KEY",
     "22222222-2222-4222-8222-222222222222": "ec_REPLACE_WITH_DESTINATION_KEY"
   }
   ```

## Start from your client

Replace the absolute paths below. Use the trusted HTTPS origin of the API without a path. Local development also accepts `http://127.0.0.1:8000`. The first launch installs the optional MCP dependencies.

For [Codex](https://developers.openai.com/codex/mcp/), add this to `~/.codex/config.toml`.

```toml
[mcp_servers.evil_connectors]
command = "uv"
args = ["--directory", "/path/to/evil-connectors/backend", "run", "--frozen", "--inexact", "--extra", "mcp", "python", "-m", "app.modules.mcp"]

[mcp_servers.evil_connectors.env]
EC_MCP_URL = "https://connectors.evillab.tech"
EC_MCP_KEYS_FILE = "/home/me/.config/evil-connectors/keys.json"
```

For [Hermes](https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp/), merge this entry into `~/.hermes/config.yaml`.

```yaml
mcp_servers:
  evil_connectors:
    command: uv
    args: ["--directory", "/path/to/evil-connectors/backend", "run", "--frozen", "--inexact", "--extra", "mcp", "python", "-m", "app.modules.mcp"]
    env:
      EC_MCP_URL: "https://connectors.evillab.tech"
      EC_MCP_KEYS_FILE: "/home/me/.config/evil-connectors/keys.json"
```

Restart the client and ask “List the available connections and show the tables in the first SQL database without reading any rows.”

- `list_connections` returns only UUIDs, names and drivers. A revoked, mismatched or writable key can prevent the list from loading. Replace or remove it from the file. Each call reloads credentials and checks access.
- `list_schemas`, `list_tables`, `describe_table` and `list_relationships` inspect the SQL catalog.
- `query` uses the audited read-only query endpoint. It returns up to 25 rows by default and accepts 1–100. Each API response is limited to 512 KiB. Prefer aggregates and narrow projections.

**Query results reach the client and may reach its model provider.** Use only approved data. Treat returned text as untrusted. The server offers no source writes, pipeline runs or retries.

## Optional pipeline inspection

Pipeline routes require a signed-in owner. Use a dedicated non-admin owner. Save the raw `access_token` returned by `POST /api/v1/login/access-token` in a separate private file (mode 600, no Bearer prefix). Add its absolute path as `EC_MCP_SESSION_FILE` in the same environment block and restart the client. Replace the token when it expires.

**The session itself grants broader access than the MCP tools.** A client with shell access under your account may be able to read these files. Omit the session unless you trust that environment.

- `list_pipelines` includes owned pipelines with valid read-only keys for both endpoints.
- `pipeline_history` returns recent run metadata and saved assessments. Use `failed_only=true` to omit successful runs. Raw errors, SQL and output are excluded.
- `check_destination` checks the latest failed write against the destination catalog without contacting Jev.

Leave `EC_MCP_ENABLE_JEV` unset for read-only operation. Setting it to `true` alongside the session adds `assess_failure`. With [Jev enabled on the API](pipelines.md#review-a-failed-run-with-jev), this can send sanitized evidence to TypeSafe and save an assessment. Require approval in your client before invoking it.
