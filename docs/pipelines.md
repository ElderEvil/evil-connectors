# Pipelines

Create a pipeline with a signed-in account. You need read access to the source and write access to the destination. The app stores the SQL encrypted and checks permissions again for each run. Connector API keys cannot manage or run pipelines.

## Prepare a destination

- For a database, create the destination table first. Use a table name or `schema.table`. Give every selected column a matching target name and compatible type. Identifiers may contain letters, digits and underscores, must start with a letter or underscore, and must fit in 63 characters.
- For RustFS or S3, create a bucket and enter a folder prefix such as `reports/monthly`. Each run creates a unique `.jsonl` object. Each line contains one JSON object keyed by the query's column names.

Each run reads the full result of one read-only statement. Filter in the query to stay within 2,000 rows, 256 uniquely named columns and 8 MiB. JSON Lines output is also limited to 8 MiB. Transfer compatible scalar values and use explicit SQL casts where necessary. Use a test destination for the first run.

For a Turso destination, each transfer uses one parameterized insert. Limit the number of rows multiplied by the column count to 32,766. Turso responses are capped at 16 MiB before the app applies the snapshot size limit.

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

Transfers append data. Repeated runs can produce duplicates. The app cannot roll back a remote write if the worker stops before it records success. Deleting a pipeline leaves previously transferred data in place.

## Monitor transfers

The dashboard and Pipelines page show the most recent worker heartbeat as online for 60 seconds. A separate thread updates it every 15 seconds, including during long transfers. An online worker can still be busy. Manual transfers work while the worker is offline.

**History** shows the last 100 attempts, newest first. Each entry records the trigger, time, duration, result and destination or failure stage. Check the destination before choosing **Retry**. A retry starts a fresh transfer. Editing pauses the schedule and keeps the history. Duplicating creates a separate paused definition. Deleting a pipeline also deletes its history.
