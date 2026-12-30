# Pipelines

Create a pipeline with a signed-in account. You need read access to the source and write access to the destination. The app stores the SQL encrypted and checks permissions again for each run. Connector API keys cannot manage or run pipelines.

## Prepare a destination

- For a database, create the destination table first. Use a table name or `schema.table`. Give every selected column a matching target name and compatible type. Identifiers may contain letters, digits and underscores, must start with a letter or underscore, and must fit in 63 characters.
- For RustFS or S3, create a bucket and enter a folder prefix such as `reports/monthly`. Each run creates a unique `.jsonl` object. Each line contains one JSON object keyed by the query's column names.

By default, each run reads the full result of one read-only statement. Filter in the query to stay within 2,000 rows, 256 uniquely named columns and 8 MiB. JSON Lines output is also limited to 8 MiB. Transfer compatible scalar values and use explicit SQL casts where necessary. Use a test destination for the first run.

For a Turso destination, each transfer uses one parameterized insert. Limit the number of rows multiplied by the column count to 32,766. Turso responses are capped at 16 MiB before the app applies the snapshot size limit.

## Incremental reads and upserts

These options are independent. Existing pipelines keep their full-result behavior until you edit them.

For example, a fulfillment service records every status change as a new event. To maintain one destination row per order, create a table with `order_id` as its primary key and use this source query.

```sql
SELECT event_id, order_id, status FROM fulfillment_events
```

1. Enable **Incremental reads** and set **Watermark column** to `event_id`. The first run starts at the lowest value. The pipeline orders the query result by that column and reads up to 1,000 rows per run. Run again to continue a backfill. The source must be a SQL database.
2. Enable **Upsert matching rows** and set **Upsert key** to `order_id`. PostgreSQL, SQLite, DuckDB and Turso can insert new orders and update the selected columns on a matching key. The key must be a single non-null column backed by a primary key or unique constraint. Include every value required for a new row.
3. Check **History**. After a successful write, the largest processed event ID becomes the watermark. An empty run leaves it unchanged and creates no S3 object. A failed run pauses scheduling and keeps the previous watermark.

Use exact output column names with simple identifiers. The watermark must be a unique, non-null signed 64-bit integer that increases as changes become visible. Each page checks an extra row for duplicate values at its boundary. The 8 MiB limit includes that row. Avoid a source `LIMIT` or `OFFSET`. Rows that appear later at or below the watermark are skipped, including edits to older rows. Give changes new sequence numbers or use a full-result upsert to refresh existing records. Neither option propagates deletions.

**Reset watermark** pauses scheduling and starts the next run from the beginning. It leaves destination data and run history intact. Editing the source, SQL, destination, target, bucket, watermark column or upsert key also clears the watermark. Renaming or changing the interval preserves it. A duplicate starts fresh. If you repoint an existing connection at a different database, review the watermark before running again.

Destination writes and recording the watermark happen in separate transactions. A crash between them can replay a batch. Inspect the destination before retrying, especially for appends, object exports or tables with triggers.

## Start a worker

Manual runs execute in the API. Scheduled runs need a separate long-running process. Use the same app database, encryption settings, network access and connector files as the API. Apply migrations first.

From the repository root, choose one of the following commands.

| Environment | Command |
| --- | --- |
| Local | `cd backend && uv run python -m app.modules.pipelines.worker` |
| Docker Compose | `docker compose run --rm backend python -m app.modules.pipelines.worker` |
| Podman Compose | `podman compose run --rm backend python -m app.modules.pipelines.worker` |

Keep the worker running while schedules are active. In the UI, choose **Enable schedule**. The first run is due after one interval. Times are stored in UTC and displayed in the browser’s local time. The worker polls every 15 seconds. After downtime, a due job runs once. Its next interval starts after completion. **Run now** also restarts the interval on an active schedule.

## Recover from interruptions

A worker reserves each pipeline before reading the source. Other workers skip a reserved pipeline. A transfer failure pauses the schedule. If the process stops mid-run, the pipeline can remain marked as running. Verify the worker has stopped and inspect the destination before retrying. After one hour, you can delete the interrupted definition and recreate it.

Repeated appends can produce duplicates. The app cannot roll back a remote write if the worker stops before it records success. Deleting a pipeline leaves previously transferred data in place.

## Monitor transfers

The dashboard and Pipelines page show the most recent worker heartbeat as online for 60 seconds. A separate thread updates it every 15 seconds, including during long transfers. An online worker can still be busy. Manual transfers work while the worker is offline.

**History** shows the last 100 attempts, newest first. Each entry records the trigger, time, duration, result and destination or failure stage. Check the destination before choosing **Retry**. A retry starts a fresh transfer. Editing pauses the schedule and keeps the history. Duplicating creates a separate paused definition. Deleting a pipeline also deletes its history.
