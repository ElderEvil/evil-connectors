# Pipelines

Create a pipeline with a signed-in account. You need read access to the source and write access to the destination. The app stores the SQL encrypted and checks permissions again for each run. Connector API keys cannot manage or run pipelines.

## Scan the list

Each row shows the source and destination, schedule, last run and status. Hover over a relative time or focus it for the exact timestamp. **Run now** (or **Retry** after a failure) and the schedule controls stay visible. **Enable** and **Start** open a confirmation. **Pause** stops future runs.

Select the pipeline name or press Enter on it for **History**, **Review SQL** for query transfers, **Edit**, **Duplicate** and **Delete**. The same area shows the upsert key, watermark and stream details when applicable. Use **Reset watermark**, **Reset offset** or **Check lag** here. Expanding the name also reveals long routes in full.

**Review SQL** opens a read-only view with the source dialect and line numbers. **Copy** copies the entire saved query, including lines outside the visible area. Press Escape to return to the pipeline.

## Explore the canvas

Switch to **Canvas** to see sources on the left, pipelines in the middle and destinations on the right. A connector used for both roles appears on both sides. Each pipeline has its own path, even when several share the same endpoints. Select a connector name to open its workspace. Select a pipeline, its path or its name in **Inspect pipeline** to see metrics and history.

Blue paths move during a run. Green paths pulse briefly when a successful transfer finishes. Red marks failures. Motion follows the system reduced-motion setting. Animation speed is illustrative. The row count comes from the last recorded run.

Drag cards by their icons, pan the background, or use the zoom and fit controls. **Reset layout** restores the automatic arrangement. Positions stay in the current canvas through live updates and data refreshes. Leaving the canvas resets the layout.

## Build a pipeline on the canvas

1. Open **Pipelines → Canvas → Edit**, even if you have no pipelines. Search by connection name or driver. Drag connections onto the grid or use **+** to add draft cards.
2. Drag from the right dot of the source to the left dot of the destination. With a keyboard or touch screen, open **Link without dragging**, choose **Source** and **Destination** in the palette and select **Link connections**. You can use the menus without adding cards.
3. Review the prefilled connections and complete the same form used by **New pipeline**. **Cancel** removes the proposed path and keeps the draft cards. **Create pipeline** saves the definition with scheduling paused. Use **List** to run a transfer or enable scheduling.

To reconnect, drag the connection end of an existing path to a new card, or link a card to the corresponding side of the pipeline. You can also open **Link without dragging**, choose the saved **Pipeline**, change either connection and select **Edit pipeline**. Review the warnings before saving. Changing either endpoint clears a saved watermark or Kafka offset. Saving any edit pauses an active schedule or stream.

See the [desktop editor](../img/pipeline-canvas.png) or the [narrow layout with the menus expanded](../img/pipeline-canvas-narrow.png).

The palette shows connections you can see. Unsupported drivers cannot be added. Destinations need write access. Kafka can only be a source and requires an upsert-capable destination. The server checks access again when you save.

Draft cards stay in memory through data refreshes. Use **×** in the palette to remove one. Leaving the editor or reloading the page warns you before discarding remaining drafts.

## Monitor runs

The dashboard shows your current pipeline status alongside a chart of completed attempts grouped by start time over the last 24 hours. Each bar covers one hour. Stripes mark failed runs. A single pipeline can fail several times and later recover. The headline counts pipelines currently marked failed, while the chart counts each failed attempt. An offline worker takes priority in the headline. The scheduled count includes each pipeline with a next run, including retries. Without completed attempts, the dashboard links to Pipelines in place of a chart.

In **Pipelines**, select **1h**, **24h** or **7d** for one-minute, hourly or six-hour intervals. Hover over a chart or focus it and use the arrow keys to inspect the same interval across all four charts. **History** scopes the charts to one pipeline. Expand any of the latest 100 attempts to see the phase, run ID and any checkpoint, output or error.

Charts include all your completed attempts in the rolling window, grouped by start time. Retries count separately. Rows per minute divides successful rows by the full time span, including idle time. Duration averages timed attempts. Success rate divides successes by completed attempts. The failure chart counts failed attempts, while the worker summary counts pipelines whose latest status is failed.

**Check lag** requests partition bounds using your current source access. It subtracts the saved next offset from the exclusive end offset. Gaps in the log mean the difference can exceed the number of readable records. Missing or out-of-range checkpoints show a status instead of an estimate. Checking lag reads no messages and advances no offsets. The retry countdown shows when the worker can try again. If a retry stays due, check the worker heartbeat.

## Check a failed database write

Expand the latest failed write in **History** and choose **Check destination**. This works with Jev disabled. It checks your current source access and destination write permission, then reads the destination catalog. **Recheck** repeats that inspection. Neither action runs source SQL, tests a write or retries the transfer. Editing the pipeline or starting another run retires the check for that attempt.

For SQLite, Turso and DuckDB, a missing table in the main schema can produce a **Preview SQL** draft when all projected types can be inferred from simple literals and no upsert key is needed. Review the target, types and constraints before using **Open destination** to make changes yourself. On servers with restricted catalog visibility, check the schema and grants before concluding a table is missing.

Column checks compare explicit names from the saved query against current metadata. Wildcards and ambiguous projections skip this comparison. Matching names cannot establish type compatibility, constraints or database write privileges. A current observation can differ from conditions at the time of failure. Saved Jev assessments remain separate.

## Review a failed run with Jev

Enable `JEV_ENABLED=true` in the backend environment and supply `TYPESAFE_API_KEY` through the API process environment or secret manager. Alternatively, set `TYPESAFE_API_KEY_FILE` to the path of a private file containing only the token. The API reads it on demand. A nonempty `TYPESAFE_API_KEY` takes precedence. Restart the API after changing settings. Keep the key out of the repository, frontend and worker. This integration runs independently of the optional Pydantic AI assistant and uses the base install.

Open **History** from the list or canvas, expand a failed attempt and select **Assess with Jev**. For the latest failed database write, check the destination first. The server rechecks the catalog before a new assessment and skips TypeSafe when it finds a missing table or column. Opening history never contacts TypeSafe. Only a signed-in pipeline owner with current access to both connectors can request a decision. Connector keys cannot invoke it.

The backend posts a single choice question to [TypeSafe System One](https://api.typesafe.ai/docs) using `jev-latest`. The only run data sent are the phase category, trigger category, duration range, number of earlier completed attempts (up to five), how many failed and how many failed in the same phase. For checked destinations the request can also include boolean flags for target visibility and matching output names. Unknown categories become `unknown`. No identifiers, names, timestamps, SQL, raw errors, credentials, offsets, output or rows are sent.

Jev selects an area to investigate. The app supplies the wording. Confidence below 75%, an explicit review choice or a suggestion inconsistent with the recorded phase requires human review. Confidence describes the choice of next check. It does not establish a root cause. Always inspect for partial writes before retrying.

The API stores the evidence, choice, confidence, review flag, model alias, policy version and assessment time with the attempt. Subsequent requests reuse the decision. Deleting the pipeline deletes its run history and assessments. If TypeSafe times out or returns an invalid response, the run remains unchanged and you can try again after one minute. There are no automatic requests, retries or changes to the schedule, data or checkpoint.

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

## Kafka and Redpanda pipelines

Each pipeline follows one partition into an existing PostgreSQL, DuckDB, SQLite or Turso table. Create a table in the destination SQL console with **Read / Write** enabled.

```sql
CREATE TABLE kafka_events (
    event_id TEXT PRIMARY KEY,
    topic TEXT,
    partition_id INTEGER,
    message_offset BIGINT,
    timestamp_ms BIGINT,
    message_key TEXT,
    headers TEXT,
    payload TEXT
);
```

1. In **Pipelines** choose **New pipeline**, a Kafka connection, a topic and a partition. Use a separate pipeline for each partition. They can share a table.
2. Choose **Earliest retained** to backfill or **New events only** to record the partition end on the first run. The latter starts collecting events from that point, so the first run writes zero rows.
3. Select a writable destination and enter `kafka_events`. Set a batch size from 1 to 500. The default is 100. The 8 MiB transfer limit can make a batch smaller.
4. Choose **Run now** for one batch or **Start stream** for recurring transfers. A worker picks up enabled streams on its next poll and schedules each new batch 15 seconds after completion. Idle polls with an unchanged offset leave the last successful result visible.
5. Check **History** and **Next offset**. **Pause** preserves the next offset. **Reset offset** pauses polling and applies the first-run choice again on the next run. Changing the topic, partition, starting position, connection IDs or target clears progress. Changing the batch size or name preserves it. Edits pause the stream.

The adapter reads full UTF-8 keys and values. Headers are JSON arrays of name and value pairs, preserving order and repeated names. A tombstone writes a row with a null payload. A non-UTF-8 record, a NUL character, an oversized record or an offset outside the retained range stops the stream for review. No consumer group is joined and no offset is committed to Kafka.

The worker locks the pipeline for one batch and saves the next offset after the destination write succeeds. If it stops after writing but before saving progress, a new worker can replay the same batch. The primary key combines the source connection ID, topic, partition and offset. Replays update matching rows. Delivery is at least once, so triggers can run again. Use a new connection ID when replacing the source cluster and a fresh destination when recreating a topic with reused offsets.

An enabled stream retries transfer errors up to three times with delays of 15, 30 and 60 seconds, subject to worker availability. After that it pauses. Lost connector access stops polling immediately. Resolve the failure before retrying. Resetting to the latest position can skip events.

## Start a worker

Manual runs execute in the API. Scheduled runs need a separate long-running process. Use the same app database, encryption settings, network access and connector files as the API. Apply migrations first.

From the repository root, choose one of the following commands.

| Environment | Command |
| --- | --- |
| Local | `cd backend && uv run python -m app.modules.pipelines.worker` |
| Docker Compose | `docker compose run --rm backend python -m app.modules.pipelines.worker` |
| Podman Compose | `podman compose run --rm backend python -m app.modules.pipelines.worker` |

Keep the worker running while schedules are active. For SQL pipelines, choose **Enable schedule**. The first run is due after one interval. Times are stored in UTC and displayed in the browser’s local time. The worker polls every 15 seconds. After downtime, a due job runs once. Its next interval starts after completion. **Run now** also restarts the interval on an active schedule.

## Alert with Uptime Kuma

Set `UPTIME_KUMA_URL` on **both the API and worker** to the internal base address of the Hetzner Kuma instance. In a restricted cluster allow outbound traffic from both workloads to that address. Leave it unset to hide alerts and disable sending. Keep Push paths out of proxy access logs.

1. Create one active **Push** monitor per pipeline in Kuma 2.x. Choose a notification channel, set **Retries** to **0**, leave **Upside Down Mode** off and set **Heartbeat Interval** in seconds. Copy the suggestion from the pipeline form. It adds 120 seconds to the schedule, or 60 seconds to a 15-second stream poll. Increase the margin for slow runs.
2. Enable **Alert with Uptime Kuma** and paste the monitor’s Push URL. Only the 32-character alphanumeric token is retained, encrypted. The pasted host and query are ignored. **Send test** marks the monitor up, even before saving (three attempts per account per minute per API process). Save and enable the schedule or start the stream.
3. Edit to replace the link or uncheck to remove it. Edits pause scheduling. Pause the Kuma monitor during planned downtime or after removal. Manual-only pipelines will trigger downtime alerts whenever idle beyond the interval.

Every completed run sends only its outcome and pipeline name. Choose a name safe to forward to chat. Success and idle stream polls send `up`, failures and recovered interruptions send `down`. Manual runs and retries count because they also reset an active schedule. **Last alert failed** means delivery failed, independently of the transfer result. Check the monitor and link, then send a test.

Delivery starts after commit with a two-second deadline, no redirects and no retries. A process exit between commit and delivery can lose a push. [Kuma’s interval check](https://github.com/louislam/uptime-kuma/blob/2.5.14/server/model/monitor.js#L746-L780) detects missed heartbeats. Use an independent monitor for a whole-host outage.

## Recover from interruptions

For SQL transfers, a worker reserves each pipeline before reading the source. Other workers skip a reserved pipeline. A transfer failure pauses the schedule. If the process stops mid-run, the pipeline stays marked as running for up to one hour. The worker or the Pipelines page then marks that attempt as failed and leaves the schedule paused. Inspect the destination before choosing **Retry**, then enable the schedule again. The app never repeats an interrupted SQL transfer by itself.

A run that outlasts its hour loses the reservation. It cannot start a write or replace a newer result afterwards. A write already in progress can still finish.

Repeated appends can produce duplicates. The app cannot roll back a remote write if the worker stops before it records success. Deleting a pipeline leaves previously transferred data in place.

## Monitor transfers

The dashboard and Pipelines page show the most recent worker heartbeat as online for 60 seconds. A separate thread updates it every 15 seconds, including during long transfers. An online worker can still be busy. Manual transfers work while the worker is offline.

**History** shows the last 100 attempts, newest first. Each entry records the trigger, time, duration, result and destination or failure stage. Check the destination before choosing **Retry**. A retry starts a fresh transfer. Editing pauses the schedule and keeps the history. Duplicating creates a separate paused definition. Deleting a pipeline also deletes its history.
