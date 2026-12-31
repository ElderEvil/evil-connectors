# Integration roadmap

Slice 21 introduced a read-only canvas. Slice 22 added [optional failure triage](pipelines.md#review-a-failed-run-with-jev). Slice 23 added a [hosted MCP endpoint](mcp.md). Slice 23.5 adds scoped personal tokens. The visual builder and later slices remain proposals.

| Slice | Focus | First useful outcome |
| --- | --- | --- |
| 22 | TypeSafe Jev decisions | Classify a failed transfer from approved metadata and suggest what to check. Extend to schema matching and intent routing. |
| 23 | Native FastAPI MCP endpoint | Explore authorized schemas, query data and inspect pipeline failures from an MCP client. |
| 23.5 | Personal MCP tokens | Use one revocable token for selected connections and capabilities. |
| 23.6 | Linux health connector | Supply [fresh Linux resource metrics](linux-health.md) to Evil Security with a scoped read-only key. |
| 24.1 | Editable pipeline canvas | Drag connections onto the canvas and link sources to destinations. |
| 24.2 | Visual column mapping | Map source columns to destination columns. |
| 24.3 | Transformations and preview | Preview a bounded sample of transformed data before writing. |
| 24.4 | Draft validation and publishing | Check the draft for errors and publish it after review. |
| 24.5 | Jev-assisted schema matching | Suggest column mappings from approved metadata for human review. |
| 25 | Judge, Executor and Verifier (JEV) | Review ambiguous or high-impact failures and explain conflicting evidence. |
| 26 | Continuous integration advisor | Summarize recurring failures, throughput changes and potential improvements on the affected paths. |

## Decision boundaries

1. Deterministic code handles permissions, validation, calculations and execution. Keep working without AI.
2. TypeSafe Jev returns a structured classification when context matters. An intent classification cannot grant access.
3. For complex cases the Executor drafts a recommendation, the Verifier challenges it against available evidence, and the Judge records disagreements or requests human review.

Keep AI optional. Define an explicit metadata allowlist for each task. Exclude credentials, SQL text, row values and raw errors. Record the evidence, confidence and decision for review. Require explicit human approval for changes and writes.

Once Evil Security and Evil Connectors have working use cases, consider sharing the TypeSafe client, JEV orchestration, decision schemas, redaction, usage budgets and evaluations in `evillab-ai`. Keep application policies in their respective projects and shared authentication and configuration in `evillab-kit`.
