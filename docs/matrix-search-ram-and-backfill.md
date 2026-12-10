# Matrix search RAM management and sidecar backfill

This document describes the RAM and shard-pruning behavior introduced for Matrix search. The runtime has no external search service; SQLite FTS5 shards and their metadata remain the persistent source used by search.

## RAM limits and eviction

`ram_cache_ttl_seconds` defaults to `18000` (five hours). Administrators can set it in **Settings → Matrix** from 0 through 1440 minutes. At zero, results, shard-path metadata, and Bloom filters are not retained in process RAM after the operation. A background task evicts expired entries every 60 seconds. The settings page displays estimated cache payload bytes and entry counts and includes an audited, CSRF-protected **Flush RAM caches** action.

The cache limits are:

| Cache | Bound | Notes |
| --- | ---: | --- |
| Search results | 512 entries / 16 MiB | Result freshness remains capped at 7 seconds. |
| Shard paths | 512 entries / 4 MiB estimated | Discovery remains wiki-scoped. |
| Bloom metadata | 2048 entries / 12 MiB | Sidecars stay on disk; RAM copies expire by TTL. |
| SQLite read connections | 0 retained | Search opens and closes short-lived read-only connections. |

Displayed occupancy is an estimate of retained Python payloads, not operating-system RSS. `gc.collect()` is requested after an explicit flush; routine eviction does not force a collection on every sweep.

## Recall-safe Bloom shard pruning

Every shard uses a compact 8 KiB Bloom sidecar generated from its FTS5 vocabulary and normalized tags. Query text is tokenized with the configured SQLite `porter unicode61` tokenizer. FTS text terms retain OR behavior: a shard is skipped only if the Bloom filter says that none of the query terms can be present. Tag filters are checked separately using their existing AND semantics.

Bloom filters may return false positives, which cause extra shard reads. They must never create false negatives. A missing, malformed, stale, unsupported, or unsafe-to-update sidecar is treated as unknown and the shard is searched normally. Index writes announce new terms before the SQLite commit and publish the new database/WAL fingerprint after commit. Deletes can leave extra Bloom bits, which only cause extra reads. Per-shard file locks serialize the startup backfill with index and delete operations.

## Existing-shard backfill and status

On startup, when Matrix is enabled, a background worker discovers `*_shard_*.db` files and processes one shard at a time through the bounded blocking-work pool. It does not rewrite wiki Markdown, raw archives, or OKF frontmatter. Search remains available during backfill and uses the safe full-shard fallback until a valid filter exists.

The authenticated `GET /api/v1/matrix/stats` response includes `bloom_backfill`:

```json
{
  "state": "running",
  "total": 1290,
  "done": 240,
  "built": 238,
  "skipped": 2,
  "failed": 0
}
```

The Matrix settings page renders the current state, progress, built count, and failures. `done` means the worker attempted the shard; a failed sidecar build never disables normal search.

## Ingest and indexing

The indexer uses a bounded asynchronous queue (64 pending jobs), waits up to 50 ms to coalesce compatible writes, and groups consecutive index operations targeting the same shard into one WAL transaction. Delete ordering is preserved. Sidecar metadata is updated within the same per-shard lock window as index changes.

## Verification and limits

On 2026-12-10, commit `d100c5f` was deployed to the connected 3.3.1.5 server. The 25-query MCP series was repeated. Selective examples reduced shards queried from 44 to 4 for `gesetze-im-internet / Grundgesetz`, 28 to 10 for `js-docs / Temporal API`, and 1,290 to 1,175 for the all-wiki `ECMAScript 2026` query. The server returned the expected result counts for these cases. Broad/common terms still touched most or all shards; the cross-wiki query took 2,279 ms. One run per query is not a controlled latency distribution or a load test. See the `dev` wiki concept `matrix-bloom-backfill-live-measurement-2026-12-10` for the full table and baseline comparison.

The local Python 3.15.2 binary had the GIL enabled, so this implementation does not claim free-threaded execution. A tag-bitmap prototype was slower than SQLite in the recorded local fixture and was not retained. The live results do not establish NAS, multi-user, petabyte-scale, or universal 2–15 ms performance. Shard discovery, FTS data, and metadata still grow with corpus size.
