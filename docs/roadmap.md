# Integration roadmap

Slice 21 introduced a read-only canvas. Slice 22 added [optional failure triage](pipelines.md#review-a-failed-run-with-jev). Slice 23 added a [hosted MCP endpoint](mcp.md). Slice 23.5 adds scoped personal tokens. Slice 24.1 adds the [editable canvas](pipelines.md#build-a-pipeline-on-the-canvas). Later slices remain proposals.

[Uptime Kuma pipeline alerts](pipelines.md#alert-with-uptime-kuma) are built. Owners can monitor failed runs and missed schedules with a Push monitor.

## Product priorities

Follow the [design rules](design.md) and work in this order.

1. **Navigation (built)** — Use Ctrl+K search across connections, tables and saved queries, a connection switcher and a full-width workspace.
2. **[Results grid](results-grid.md) (built)** — Sort, filter, copy and export data in the shared grid.
3. **[SQL editor](sql-editor.md)** — Highlighting, completion and query tabs are available. Cancelling a running query remains open.
4. **[Row editing](results-grid.md#edit-postgresql-rows) (built for PostgreSQL)** — Review inserts, updates and deletes before saving them together.
5. **[Comparison](results-grid.md#compare-two-results) (built)** — Match rows by key and compare tables or queries across connections.
6. **Paste data** — Paste CSV or JSON into a table and review the rows before writing.
7. **Visual column mapping** (24.2).
8. **Transformations and preview** (24.3).
9. **Draft validation and publishing** (24.4).

Small bug fix outside this sequence — close the mobile menu after navigation so it does not cover the destination page.

Slices 24.5, 25 and 26 are paused until all nine priorities are complete.

Cloud consoles, terminals, containers, chat and email, market data, 3D views and general AI agents are out of scope. Security checks belong in Evil Security.

## Integration slices

| Slice | Focus | First useful outcome |
| --- | --- | --- |
| 22 | TypeSafe Jev decisions | Classify a failed transfer from approved metadata and suggest what to check. Extend to schema matching and intent routing. |
| 23 | Native FastAPI MCP endpoint | Explore authorized schemas, query data and inspect pipeline failures from an MCP client. |
| 23.5 | Personal MCP tokens | Use one revocable token for selected connections and capabilities. |
| 24.1 | Editable pipeline canvas (built) | Drag connections onto the canvas and link sources to destinations. |
| 24.2 | Visual column mapping | Map source columns to destination columns. |
| 24.3 | Transformations and preview | Preview a bounded sample of transformed data before writing. |
| 24.4 | Draft validation and publishing | Check the draft for errors and publish it after review. |
| 24.5 | **Paused** — Jev-assisted schema matching | Suggest column mappings from approved metadata for human review. |
| 25 | **Paused** — Judge, Executor and Verifier (JEV) | Review ambiguous or high-impact failures and explain conflicting evidence. |
| 26 | **Paused** — Continuous integration advisor | Summarize recurring failures, throughput changes and potential improvements on the affected paths. |

## Decision boundaries

1. Deterministic code handles permissions, validation, calculations and execution. Keep working without AI.
2. TypeSafe Jev returns a structured classification when context matters. An intent classification cannot grant access.
3. For complex cases the Executor drafts a recommendation, the Verifier challenges it against available evidence, and the Judge records disagreements or requests human review.

Keep AI optional. Define an explicit metadata allowlist for each task. Exclude credentials, SQL text, row values and raw errors. Record the evidence, confidence and decision for review. Require explicit human approval for changes and writes.

Once Evil Security and Evil Connectors have working use cases, consider sharing the TypeSafe client, JEV orchestration, decision schemas, redaction, usage budgets and evaluations in `evillab-ai`. Keep application policies in their respective projects and shared authentication and configuration in `evillab-kit`.
