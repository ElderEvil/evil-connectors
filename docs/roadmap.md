# Integration roadmap

Slice 21 introduced a read-only canvas. Slice 22 added [optional failure triage](pipelines.md#review-a-failed-run-with-jev). Slice 23 adds a [hosted MCP endpoint](mcp.md). Schema mapping, intent routing and the later slices remain proposals.

| Slice | Focus | First useful outcome |
| --- | --- | --- |
| 22 | TypeSafe Jev decisions | Classify a failed transfer from approved metadata and suggest what to check. Extend to schema matching and intent routing. |
| 23 | Native FastAPI MCP endpoint | Explore authorized schemas, query data and inspect pipeline failures from an MCP client. |
| Proposed | Visual pipeline builder | Connect nodes, map columns, preview transformations and validate a draft before saving. |
| 24 | Judge, Executor and Verifier (JEV) | Review ambiguous or high-impact failures and explain conflicting evidence. |
| 25 | Continuous integration advisor | Summarize recurring failures, throughput changes and potential improvements on the affected paths. |

## Decision boundaries

1. Deterministic code handles permissions, validation, calculations and execution. Keep working without AI.
2. TypeSafe Jev returns a structured classification when context matters. An intent classification cannot grant access.
3. For complex cases the Executor drafts a recommendation, the Verifier challenges it against available evidence, and the Judge records disagreements or requests human review.

Keep AI optional. Define an explicit metadata allowlist for each task. Exclude credentials, SQL text, row values and raw errors. Record the evidence, confidence and decision for review. Require explicit human approval for changes and writes.

Once Evil Security and Evil Connectors have working use cases, consider sharing the TypeSafe client, JEV orchestration, decision schemas, redaction, usage budgets and evaluations in `evillab-ai`. Keep application policies in their respective projects and shared authentication and configuration in `evillab-kit`.
