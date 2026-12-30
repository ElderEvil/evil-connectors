# Object storage

Choose **RustFS / S3** for a path-style S3 endpoint. Use the API URL without a bucket or path. Use HTTPS for remote storage. A containerized backend needs an endpoint reachable from inside its container.

The [local startup script](../scripts/start-rustfs.sh) binds the API and console to loopback ports 9000 and 9001. It reuses the `evil-connectors-rustfs-data` volume and stores local administrator credentials in `$XDG_CONFIG_HOME/evil-connectors/rustfs.env` (default `~/.config/evil-connectors/rustfs.env`). Use the console to create buckets and a dedicated storage user.

## Access and limits

The connection test lists buckets. Grant permission to list buckets and restrict object access to the intended data. [Sharing and API keys](access.md) apply to the **whole connection**. Readers can browse, preview and download accessible objects. Writers can also upload, rename and delete them. Removing a connection leaves stored objects intact.

Search matches the start of a name in the current folder. Previews support UTF-8 CSV with headers, JSON and Parquet up to 4 MiB and 64 columns. The grid shows up to 50 rows and shortens long text cells to 512 characters. The schema assistant is unavailable for storage.

## Query files with DuckDB

Select a CSV, JSON or Parquet object and choose **Open in SQL**. Review the draft and click **Run query**. Switching back to **Objects** preserves your folder and selection. Readers and writers both use read-only SQL.

For example, combine monthly files and join them with a customer list on the same connection.

```sql
SELECT c.city, sum(o.amount) AS revenue
FROM read_parquet('s3://reports/orders/2026-*.parquet') o
JOIN read_json('s3://reports/customers.json') c ON c.id = o.customer_id
GROUP BY c.city
ORDER BY revenue DESC;
```

Use `read_csv`, `read_json` or `read_parquet` with one single-quoted S3 URI matching the extension. Double embedded apostrophes. One `*` in a filename matches entries in that folder only. Narrow the prefix if a pattern needs more than 10 listing pages (up to 5,000 entries). Matching files combine by column name.

The backend downloads up to 32 distinct files totaling 32 MiB per query, even with a SQL `LIMIT`. DuckDB runs in memory with access restricted to the temporary copies. The backend removes them after each query. The 15-second execution timer starts after downloading. The console displays up to 500 rows.

API clients can send a single `SELECT` or `WITH … SELECT` to `POST /api/v1/connectors/{connector_id}/query` with `sql` and optional `max_rows`. Use the object API for writes.

## API

Create a connector with driver `s3`, `endpoint`, `region`, `access_key_id` and the secret key in `password`. The backend encrypts the secret and omits it from responses.

All paths below start with `/api/v1/connectors/{connector_id}/storage`. Pass `bucket` as a query parameter except when listing buckets.

| Request | Parameters |
| --- | --- |
| GET /buckets | Lists bucket names. |
| GET /objects | Optional `prefix`, `limit` (1–500, default 100) and `token` from the previous page’s `next_token`. |
| GET /metadata, /preview or /download | Pass the full object `key`. |
| POST /upload | Pass `key` and a multipart `file` up to 32 MiB. |
| POST /rename | Send a JSON body with `key`, `destination` and `etag`. |
| DELETE /objects | Pass `key` and `etag`. |

Use the ETag exactly as returned, including its quotes. The provider must support conditional writes to prevent overwrites. Rename copies the object within its bucket and then deletes the original. If deletion fails, refresh and check both keys before retrying.
