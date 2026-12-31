# Linux health for Evil Security

A Linux health connection reads a small JSON snapshot from one monitored host over HTTPS. Evil Security supplies only a connection UUID and a read-only connection key. Connectors authenticates to the source and returns the measurements. Security evaluates the checks. The endpoint accepts no commands, paths or hostnames from the caller.

## Publish a snapshot

Use a trusted HTTPS file service that checks a bearer token on every request. Restrict access to the Connectors backend, disable directory listing and caching, and serve only `/linux-health.json`. The certificate must be trusted by the Connectors HTTP client. The collector does not start a server or configure access.

On the host, run [the standalone collector](../backend/scripts/linux_health.py) as an unprivileged account with Python 3.14. It reads memory and swap counters, load, CPU count and filesystem usage. It checks clock synchronization with a fixed `timedatectl` invocation when available. To publish once into an existing private directory shared with the file service, run the following from the repository root.

```bash
set -eu
umask 027
directory=/srv/private-metrics
temporary=$(mktemp "$directory/.snapshot.XXXXXX")
trap 'rm -f "$temporary"' EXIT
python3.14 backend/scripts/linux_health.py > "$temporary"
chmod 640 "$temporary"
mv "$temporary" "$directory/linux-health.json"
```

Give the file service read access through the directory's shared group. Refresh every minute with your existing scheduler. Run on the intended host because a container may report its own filesystem or CPU limits.

Example source payload, with an illustrative Unix timestamp in seconds

```json
{
  "captured_at": 1798761600,
  "memory": 67.4,
  "swap": null,
  "load": 1.25,
  "cpus": 4,
  "disk": 73,
  "inodes": 12,
  "sync": "yes"
}
```

All fields are required. Use null for an unavailable reading. Memory and swap are percentages used. Load is the five-minute average before division by CPU count. Disk and inode usage are whole percentages rounded up. The collector measures `/` when it is writable. On systems with a read-only root image, such as Bazzite, it measures `/var` instead. If that fallback is read-only or inaccessible, both readings are null. Filesystems without inode counts report null for inodes. Sync is `yes`, `no` or null. Snapshots older than 120 seconds, more than five seconds ahead or missing every measurement are unavailable.

## Connect the applications

1. In **Connections → New connection**, select **Linux health**. Enter a URL such as `https://metrics.example/linux-health.json` and the source bearer token. Test and save. The source token is encrypted and must be re-entered if the endpoint changes.
2. Open **Manage access**. Copy the connection UUID and issue an expiring read-only connection key. Keep the key in a secret manager. A write key, personal MCP token or sign-in session cannot retrieve these measurements.
3. In an Evil Security installation with connected health enabled, use the Connectors origin, connection UUID and new key. Keep the source token in Connectors. This integration does not enable hosted audits or scheduled imports.

To verify with the connection key in `EC_READ_KEY`, run

```bash
curl --fail-with-body "$EC_ORIGIN/api/v1/connectors/$CONNECTION_ID/linux-health" \
  -H "Authorization: Bearer $EC_READ_KEY"
```

A successful response has `Cache-Control: no-store`. It contains the seven measurement fields, `version` set to `linux_health/1` and the authorized `connection_id`. The collector timestamp is used only for freshness checks. No host address or source credential is returned.

Revoked and expired keys receive HTTP 401. Valid credentials with the wrong scope receive 403. Malformed or oversized snapshots (over 8 KiB) return 502. Redirects, timeouts and unavailable or stale sources return 503. Each HTTPS fetch has a single eight-second deadline covering connection setup, response headers and the entire body. Receiving another chunk does not extend it. Each request checks access again and fetches a new snapshot. There is no fallback to old data.
