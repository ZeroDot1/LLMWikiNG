# Knowledge Maintenance and Agent Workflow

## Ingest then consolidate

Ingest first archives the input and creates source-attributed OKF v0.3 pages. It does not silently rewrite existing concepts. After ingest, use the Web UI's **Find related pages and prepare agent prompt** action or call `okf_context_pack` / `POST /api/v1/wikis/{wiki}/context-pack` with the new page title and key terms.

Treat the returned excerpts as navigation hints. Read the complete new page, every relevant existing page, and the archived originals before editing factual claims. Add reciprocal Markdown links when they help readers follow the relationship. Update existing summaries only when the cited evidence supports the update. Preserve source dates and conflicting versions. If evidence does not settle a conflict, leave it open in the source-review workflow for a human.

The context pack uses Matrix/FTS-ranked results, reads at most 12 candidate pages, caps each file read at 512 KiB, and enforces a conservative estimated-token budget. It does not load the complete MAGMA graph. The compatibility `hops` argument is not applied; the response declares zero graph hops. If Matrix shards are unavailable, the configured local-search fallback can scan the selected wiki. Token estimates are not model-specific token counts.

## Scheduled maintenance

The server starts a background task that waits 45 seconds after startup, then runs a serial lint pass across all configured wikis when the last successful run is at least 24 hours old. A SQLite lease prevents duplicate daily scans across server workers. The worker runs outside the ASGI request loop, persists summaries in `data/maintenance_audits.sqlite3`, and retains completed run history for up to 180 days. Keep this database with persistent application data during container replacement.

Read the latest summary in the Web UI at **Wiki Health Check**, REST `GET /api/v1/maintenance/audit` (optionally `?wiki=<slug>`), or MCP `okf_maintenance_audit_status`. Use `okf_lint` / `GET /api/v1/wikis/{wiki}/lint` for detailed current findings and specific page records.

The scheduled audit reports structural issues, old page-edit candidates, changed archived sources, and recorded newer source dates. These are review signals; they do not prove a claim is false. A weekly five-page source spot-check prompts a person or agent to compare claims with archived originals. Agentic checks are fallible. Record concrete mismatches in Claim review with their source IDs, and leave ambiguous cases open for a human.

## Limits

- The daily audit scans each wiki's Markdown corpus. It is serial and off the request loop, but still consumes disk I/O and worker capacity. Very large or network-mounted corpora need incremental linting and representative operational measurements before the daily interval is treated as suitable.
- The audit does not automatically identify every semantic contradiction or decide factual truth.
- The five-page weekly sample is not a corpus-wide accuracy estimate.
- Context packing bounds response size and per-page reads. Search cost can still depend on corpus size when local fallback search is active.

## Verification interfaces

REST:

```http
GET /api/v1/maintenance/audit?wiki=main
```

MCP:

```text
okf_maintenance_audit_status(wiki="main")
```

The persistent report contains counts and at most 25 sample identifiers per finding category and wiki. It does not copy page contents or source passages into the audit database.
