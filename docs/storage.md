# Object storage

Choose **RustFS / S3** for a path-style S3 endpoint. Use the API URL without a bucket or path. Use HTTPS for remote storage. A containerized backend needs an endpoint reachable from inside its container.

The [local startup script](../scripts/start-rustfs.sh) binds the API and console to loopback ports 9000 and 9001. It reuses the `evil-connectors-rustfs-data` volume and stores local administrator credentials in `$XDG_CONFIG_HOME/evil-connectors/rustfs.env` (default `~/.config/evil-connectors/rustfs.env`). Use the console to create buckets and a dedicated storage user.

## Access and limits

The connection test lists buckets. Grant permission to list buckets and restrict object access to the intended data. [Sharing and API keys](access.md) apply to the **whole connection**. Readers can browse, preview and download accessible objects. Writers can also upload, rename and delete them. Removing a connection leaves stored objects intact.

Search matches the start of a name in the current folder. Previews support UTF-8 CSV with headers, JSON and Parquet up to 4 MiB and 64 columns. The grid shows up to 50 rows and shortens long text cells to 512 characters. SQL and the schema assistant are unavailable for storage.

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
