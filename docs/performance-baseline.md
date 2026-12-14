# Performance Baseline

### Free-threaded duplicate-page similarity scan: 2026-12-14

`find_similar_pages()` previously read, parsed, tokenized, and scored each top-level page serially. For wikis with more than 512 Markdown files, the scan now uses a process-wide four-worker `ThreadPoolExecutor` with batches of 100 and at most four submitted batches at a time. The incoming token set is frozen before workers receive it. Page token cache reads/writes and eviction continue to use `_SIMILARITY_CACHE_LOCK`; each task returns local findings, and the caller merges batches in scan order before applying the existing score threshold and stable sort. Small wikis keep the serial path.

Reproduce with `PYTHONPATH=backend:. .venv-freethreaded/bin/python scripts/benchmark_similarity_free_threaded.py`. The script requires the GIL-disabled runtime and compares the pre-change serial loop with the bounded implementation. It creates a temporary local wiki with 1,500 or 5,000 Markdown pages. Each page has OKF frontmatter, a title, 100 shared-vocabulary terms, and two page-specific terms; the query has a 140-term set from the same 500-term vocabulary. Five cold-cache and nine warmed-cache samples were run per implementation and size, without tracemalloc. All serial and parallel result lists matched exactly.

Environment: local Linux, CPython 3.15.2 free-threaded (`Py_GIL_DISABLED=1`, GIL disabled), temporary local filesystem. Median wall times:

| Pages | Cache | Serial median | Bounded threads median | Change |
| ---: | --- | ---: | ---: | ---: |
| 1,500 | cold | 136.31 ms | 45.08 ms | 66.9% lower |
| 1,500 | warm | 10.42 ms | 10.78 ms | 3.5% higher |
| 5,000 | cold | 459.94 ms | 150.58 ms | 67.3% lower |
| 5,000 | warm | 38.15 ms | 36.60 ms | 4.1% lower |

Cold tokenization/parsing is the main gain; warm results are close and include a small regression at 1,500 pages. No user wiki, NAS, production load, or concurrent-user throughput was measured. Filesystem metadata and directory enumeration remain per-call costs, and the worker limit is process-wide. The benchmark does not establish a general speedup for smaller wikis or other workloads.

### WebUI wiki navigation metadata: 2026-12-07

`list_wikis()` added recursively computed file/page/size statistics for every wiki. The global WebUI render context called it for every authenticated HTML response, so uncached or expired per-wiki statistics could put recursive filesystem walks on normal page navigation. HTML routes that only need sidebar metadata now call `list_wikis(include_stats=False)`. The sync-status badge also returns its cached/stale value immediately and schedules a deduplicated refresh in a bounded two-worker pool instead of scanning Markdown synchronously in the render path; wiki cache invalidation marks the badge as pending and schedules a refresh.

A local synthetic Python fixture with eight wiki directories and 500 files per wiki measured the `list_wikis()` call (five repetitions, cache invalidated between repetitions) at 23.605, 22.609, 22.352, 22.727, and 23.290 ms with recursive statistics (median 22.727 ms), versus 0.074, 0.036, 0.033, 0.032, and 0.031 ms for metadata-only (median 0.033 ms; 99.85% lower). The regression tests assert metadata-only listing never invokes the recursive stats function, authenticated HTML navigation can render with that function disabled, and a deliberately blocked sync scan does not block the caller. These are local synthetic measurements, not live NAS/server or concurrent-user timings; unrelated dashboard analytics and actual storage latency are not measured here.

### Pending-ingest raw-source lookup: 2026-12-06

`get_pending_files()` previously called `find_wiki_slug_for_raw()` for every raw file; each call reopened and scanned every top-level Markdown page. On Python 3.15.2, a synthetic fixture with 250 raw files and 1,000 wiki pages (none referenced as pending) measured 1,000.891, 999.513, 998.539, 997.088, and 997.762 ms before (998.539 ms median). Building one source-to-slug index per scan returned the identical pending result in 6.575, 5.860, 5.631, 5.444, and 5.398 ms (5.631 ms median), a 99.44% reduction or about 177× faster for this fixture. A regression check confirms the wiki root is resolved only once per scan, and tests verify a referenced raw source remains excluded. This remains O(P + R) work and O(S) index memory for P wiki pages, R raw files, and S declared source values; it does not demonstrate NAS, multi-user, production, or petabyte-scale performance. The source parser preserves the previous top-level `source:` matching semantics.

This file records reproducible response-time samples before a deployment so later measurements can be compared against the same server and operations. Measurements are end-to-end wall time and include client/network overhead; they are not isolated server CPU timings.

## Baseline: 2026-12-06

The live instance was still running version **3.3.0** and had not received the local changes being developed on this date. The user data and container were left untouched.

### Web server

Read-only `GET /LLMWikiNG/login` requests returned HTTP 200. One initial request completed in **228.6 ms**. Five immediately following requests measured:

| Samples | Minimum | Median | Mean | Maximum |
| --- | ---: | ---: | ---: | ---: |
| 5 warm requests | 16.1 ms | 24.3 ms | 24.6 ms | 34.6 ms |

The first request is kept separate because application caches may be cold. The observed 404 from a probe to `/LLMWikiNG/health` is not a valid health check and is excluded from this baseline.

Reproduce the login measurement from a machine with equivalent network access:

```sh
for i in 1 2 3 4 5; do
  curl --max-time 10 -sS -o /dev/null \
    -w "sample=$i code=%{http_code} total=%{time_total} starttransfer=%{time_starttransfer}\n" \
    http://<server>/LLMWikiNG/login
done
```

Record the first request separately from the next five. Do not follow redirects or submit credentials.

### MCP server

Each operation was called three times sequentially through the configured MCP connection. Values are wall-clock duration around the MCP tool call, rounded to milliseconds.

| MCP operation | Parameters | Samples | Median | Mean |
| --- | --- | --- | ---: | ---: |
| `okf_system_status` | no arguments | 44, 51, 40 ms | 44 ms | 45.0 ms |
| `okf_search` | `wiki=llmwiking-source`, query `authentication require_login login page` | 1,535, 1,559, 1,554 ms | 1,554 ms | 1,549.3 ms |
| `okf_matrix_search` | `wikis=llmwiking-source`, query `authentication login navigation`, `limit=5` | 1,411, 1,407, 1,448 ms | 1,411 ms | 1,422.0 ms |

To compare after an update, repeat the same operations with the same MCP client, arguments, server, and network path. Keep cold and warm runs separate, and record server version, number of repetitions, and whether searches used the same index contents. These samples are a baseline, not a performance guarantee or a controlled load test.

### Local Matrix search comparison: 2026-12-06

Before changing the searcher, a synthetic local fixture with 512 empty SQLite FTS5 shard databases (128 for the requested wiki and 384 unrelated) took a **116.8 ms median** over four searches. The updated implementation queried only the requested wiki's 128 shards. Seven runs took 22.33, 22.47, 22.73, 22.74, 22.84, 22.86, and 72.73 ms (**22.74 ms median**). This is an 80.5% lower median wall time in this fixture, with zero failed shards. It is an isolated fan-out comparison, not a live-server or content-heavy benchmark. The local code has not been deployed to the live instance, so the remote MCP measurements above are still pre-change.

Reproduce the scenario by creating 128 shard files named `target_shard_<n>.db` and 384 named `other_shard_<n>.db`, each with the Matrix `docs` table and FTS5 table, then run seven `MatrixSearcher.search(["target"], "needle")` calls. Check that `shards_available` and `shards_queried` are both 128 and `shards_failed` is zero.

### Bounded Matrix write queue: 2026-12-06

A local synthetic enqueue benchmark attempted 5,000 distinct 20 KB documents without running the database worker. The original unbounded queue accepted all 5,000 jobs, used a 97.36 MiB traced peak, and took 57.37 ms to enqueue. With the new 64-job cap, the synchronous non-blocking API accepts at most 64 jobs and reports overload; it took 11.89 ms and used a 1.26 MiB traced peak. That is a 98.7% lower measured peak allocation for this producer-only fixture. The async API is used by production producers and waits for queue capacity, applying backpressure instead of dropping sync work. This benchmark does not include SQLite throughput or network load.

### Tag backfill store reads: 2026-12-06

With a 78,901-byte `tags.json` containing 5,000 tags, 2,000 calls to `auto_generate_tags_for_content` took 883.5 ms when each call reloaded and parsed the store. A wiki backfill now passes one in-memory set of existing tags through the full scan; the same 2,000 operations took 14.9 ms (98.3% lower wall time). This isolates tag generation and does not include Markdown disk writes or index rebuilding.

### Local file-search fallback cache: 2026-12-06

A synthetic wiki with 1,500 Markdown files (333,060 bytes total) was searched using the same local fallback implementation before and after the cache change. The old implementation had medians of 154.98 ms for a selective query returning one page and 158.42 ms for a common query returning 20 pages. The new implementation returned the same result counts; repeated warm searches measured 7.61 ms and 8.94 ms respectively (about 95.1% and 94.4% lower wall time). The cache is invalidated by file modification time and size and capped at a conservative, approximate 16 MiB accounting budget. This is a local synthetic warm-cache comparison, not a live-server, cold-storage, or petabyte-scale benchmark.

### Markdown rendering link lookup: 2026-12-06

On Python 3.14.10, a synthetic wiki with 1,200 Markdown files was rendered 35 times using the same short Markdown input. Before the change, each render recursively enumerated all Markdown files: the first render took 24.64 ms and the 34 warm renders had a 5.84 ms median (6.27 ms p95). The page renderer already loads the cached page catalogue before rendering, so link resolution now reuses that catalogue. With it warm, rendering measured 0.37 ms median (0.62 ms p95), about 93.7% lower warm median latency. This measures only the local rendering function with warm page-catalogue state; it is not an end-to-end HTTP measurement or a large-dataset scalability claim.

### Lint cross-link suggestion pass: 2026-12-06

A 1,000-page synthetic wiki (2.78 MB of Markdown; all pages orphaned and no cross-title mentions) was used to compare the prior nested title-by-page search with the new single-pass Aho-Corasick matcher. Three focused runs of the old search measured 9,908.0, 9,658.6, and 9,654.5 ms (9,658.6 ms median); the new matcher measured 115.3, 116.3, and 115.1 ms (115.3 ms median), a 98.8% lower median. Full lint on the same fixture measured 1,690.4 ms before and 543.9 ms after the change in separate single runs. Output is bounded at 5,000 link suggestions and reports when results were truncated. This synthetic CPU benchmark does not include NAS I/O, concurrent load, or large-scale storage.

### Wiki statistics cache: 2026-12-06

A controlled local comparison ran both the uncached calculation and cached `get_wiki_stats` on Python 3.15.2 with the same synthetic 1,200-page, 147,600-word wiki. Seven uncached calls took 12.813, 11.065, 10.853, 10.687, 10.792, 10.739, and 10.718 ms (10.792 ms median). Seven cached-path calls (one cold, six warm) took 10.520, 0.014, 0.007, 0.005, 0.005, 0.005, and 0.005 ms; the warm median was 0.005 ms. Both paths returned 1,200 pages, 147,600 words, one raw file, and one export. After adding a page and raw file and explicitly invalidating, counts immediately changed to 1,201 pages and two raw files.

An earlier exploratory before-run used system Python 3.14.10 and measured 11.02–12.41 ms; it is excluded from the controlled before/after comparison because the runtime differed. The cache is invalidated on the shared wiki mutation path and successful ingest, and expires after 30 seconds to tolerate direct external filesystem changes. This is a local synthetic warm-cache comparison; it does not demonstrate NAS or large-scale storage latency. The focused `TestGetWikiStats` pytest selection did not reach its assertions: the modified autouse fixture in `tests/conftest.py` tries to set the removed `services.markdown.WIKI_DIR` attribute.

### Fallback search tag normalization: 2026-12-06

The local Markdown fallback normalized every page's tags repeatedly for each query, even when many pages shared the same tag set. A per-search cache now normalizes each distinct tag tuple once. On Python 3.15.2, both code versions were run in the same process against the same 1,500-page fixture (eight tags per page); the page-file cache was warmed before collecting nine samples per version. The complete result objects were identical (10 returned hits).

| Version | Nine wall-time samples (ms) | Median |
| --- | --- | ---: |
| Before | 20.756, 20.916, 20.761, 20.682, 20.539, 20.432, 20.393, 20.501, 20.661 | 20.661 |
| After | 9.704, 9.414, 9.261, 9.317, 9.276, 9.195, 9.371, 9.360, 9.180 | 9.317 |

The warm median decreased by 54.9%. This measures only local fallback search on a synthetic, filesystem-cache-warm fixture. It is not a cold-storage, multi-user, remote-server, or petabyte-scale result. The initial cache fill was excluded from both sets.

### Matrix delta-sync fingerprint reuse: 2026-12-06

An unchanged Matrix delta-sync previously reread and hashed every Markdown body to determine that nothing changed. Fingerprints are now reused when device, inode, modification time, change time, and size all match the previously persisted metadata. The same snapshot is also passed to the post-sync cache refresh, so unchanged bodies are not hashed a second time. Old caches without the expanded signature are rehashed once and then upgraded naturally.

On Python 3.15.2, a synthetic wiki with 3,000 pages (1,215,890 Markdown bytes) was seeded with a complete cache and measured with nine unchanged delta checks. Before: 25.466, 24.597, 25.238, 25.483, 24.878, 24.684, 24.569 ms (median 24.878 ms). After: 17.147, 17.213, 17.717, 18.429, 17.837, 17.277, 18.115, 17.245, 17.378 ms (median 17.378 ms), 30.1% lower. The initial after-run migrated old metadata and was excluded. Added and removed pages were detected; an edit whose original mtime was restored was also detected through ctime. This fixture uses local storage and does not model NAS, parallel user load, or petabyte catalogs.

### Dashboard rendering with 10,000 pages: 2026-12-06

A local synthetic dashboard route benchmark used Python 3.15.2 and 10,000 page records with cached modification times. Before the optimization, the warm route median was 49.128 ms and generated 1,954,433 bytes of HTML; it also exposed every page as a sidebar link and performed per-page metadata checks while selecting six recent pages. After removing the corpus-sized sidebar and maintaining only a six-entry heap for recent pages, the isolated route computation measured 3.110 ms warm median over 11 samples (3.087, 3.131, 3.018, 3.063, 3.071, 3.212, 3.116, 3.118, 3.168, 2.976, 3.110 ms). The six returned slugs were the exact six highest timestamps. A separate template render measured 0.657 ms and 8,849 bytes for the navigation shell, with zero page links. The prior 49.128 ms included template rendering, while the final 3.110 ms route sample used a mocked renderer, so those route medians are not directly comparable; the rendered HTML-size reduction is the more direct comparison. The synthetic fixture is not a live-server, NAS, or multi-user benchmark.

### Matrix search semaphore lifetime and cross-loop limit: 2026-12-06

A repeated-loop probe found that the previous process-global dictionary keyed by event loops retained each closed loop and its semaphore. On Python 3.15.2, 1,000 sequential `asyncio.run()` acquire/release cycles retained 1,000 loop entries and increased current traced allocations by 2,575,339 bytes (2,577,811-byte peak delta). The replacement uses one process-wide bounded thread semaphore; its uncontended acquire is non-blocking on the event loop, and contended waits are offloaded. The same 1,000-cycle probe retained no loop-keyed entries and measured a 2,987-byte current allocation delta (29,035-byte peak delta), about 99.88% less retained traced memory in this probe. Five 200-cycle batches measured 15.911, 15.742, 15.718, 15.549, and 15.298 ms (15.718 ms median) after, versus 15.366 ms median before; the roughly 2.3% difference is within a small, tracemalloc-instrumented microbenchmark and is not claimed as a throughput improvement. A four-event-loop concurrency probe ran 128 tasks in 48.485 ms and observed peak process-wide concurrency of exactly 32, matching the configured cap; the prior per-loop semaphores could allow up to 128 concurrent operations across those four loops. Regression tests confirmed concurrency bounds and that closed event loops can be collected. This synthetic control-path probe is not a full SQLite query, NAS, multi-user production, or petabyte-scale benchmark.

### Wiki-scoped Matrix shard discovery: 2026-12-06

The searcher previously cached a global list of every `*_shard_*.db` path, then filtered that list for each requested wiki. With a synthetic 128,000-path catalog (500 wikis × 256 shards), the equivalent warm global filter took 4.647 ms median across nine runs. The updated searcher probes only the requested wiki's configured shard names and keeps a bounded 512-entry per-wiki cache invalidated by the Matrix directory modification time. With 256 actual target shard files, cold discovery took 0.622 ms; warm discovery measured 0.010, 0.005, 0.003, 0.002, 0.002, 0.002, 0.002, 0.002, and 0.002 ms (0.002 ms median). The candidate set and ordering matched. This synthetic path-selection benchmark does not include SQLite query time, very large directory lookup behavior, remote storage, concurrent production load, or petabyte-scale operation.

### Rejected wiki-stat scan parallelization experiment: 2026-12-06

A per-wiki refresh lock was tested to avoid holding the global statistics lock during recursive walks. On Python 3.15.2, four cold scans of separate synthetic wikis with 2,000 Markdown files each, dispatched to four threads, measured 50.479, 48.855, 49.640, 48.510, 49.003, 50.977, and 50.154 ms (49.640 ms median) with the existing globally serialized refresh. The per-wiki-lock prototype measured 95.899, 95.121, 97.051, 107.666, 94.586, 96.998, and 95.183 ms (95.899 ms median). Parallel directory walks roughly doubled elapsed time on this local filesystem, likely from concurrent metadata I/O contention, so the prototype and its test were discarded. This is a negative result for this storage environment; a different storage backend may behave differently. No production code change was retained.

### Duplicate Matrix statistics shard scan: 2026-12-06

The Matrix stats API called both `MatrixIndexer.get_stats()` and `MatrixSearcher.get_stats()`, and each independently globbed and statted the same shard files. On Python 3.15.2 with 10,000 synthetic shard files, two consecutive scans took 27.797, 22.809, 26.782, 26.930, 22.698, 24.236, 24.783, 26.554, and 23.796 ms (24.783 ms median); one scan took 11.933, 11.901, 14.344, 12.545, 12.328, 11.528, 12.960, 11.516, and 11.965 ms (11.965 ms median). The stats route now skips the indexer's redundant shard walk and reuses the searcher's shard count and size while retaining queue and registry-size stats. The synthetic scan cost fell about 51.7%. Regression checks verify that the skip path does not glob shards; route integration and storage behavior still require deployment-level verification. This measures filesystem enumeration only, not SQL registry counts or remote storage.

### Wiki analytics single-pass and MCP usage aggregation: 2026-12-06

The wiki analytics calculation previously opened each page once to count tags and links and a second time to calculate bridge tags. It now reuses the outgoing-link list from the first pass and also returns tag coverage, unique-tag count, internal-link count, isolated-page count, and page-type totals. A same-process synthetic comparison on Python 3.15.2 used 1,500 Markdown pages, seven runs, cleared the page cache for every sample, and verified the result totals. Before: 350.548, 351.292, 348.442, 347.357, 348.753, 348.285, and 347.534 ms (348.442 ms median; 4,500 page-file reads per run including catalogue and two analytics passes). After: 336.853, 337.086, 340.096, 335.987, 335.590, 336.528, and 335.849 ms (336.528 ms median; 3,000 reads). The controlled median fell 3.4% and analytics-specific page reads fell from 3,000 to 1,500. A later repeat measured the optimized function alone with the page catalogue stubbed and only the analytics reads counted: 165.403, 161.083, 161.220, 161.014, 161.109, 161.722, and 162.058 ms (161.220 ms median; 1,500 reads). This later isolated measurement is not directly comparable to the complete before/after route scan.

MCP tool rankings previously counted only the newest 500 audit rows while the total used all rows. They now use one indexed SQLite aggregation across all audit history and exclude the write-concept sub-event consistently. On a synthetic database with 51,000 MCP audit rows (50,000 tool calls and 1,000 write sub-events), nine full aggregation calls measured 14.965, 14.982, 15.471, 15.330, 15.094, 15.047, 15.107, 14.746, and 14.791 ms (15.047 ms median). It returned 50,000 total calls and the exact 50,000-call search ranking. This is a local SQLite benchmark, not a NAS, deployment, or concurrent-load measurement.

### Knowledge graph candidate indexing: 2026-12-06

The graph-building function compared every page title against every page body and tested every page pair for shared tags. The following isolated benchmark used prebuilt page metadata so the measurement isolates graph construction from the catalog scan. A synthetic Python 3.15.2 wiki used unique titles, unique tags, no links, and five runs per size; all runs returned the expected node count and zero edges. Before: 250 pages median 52.320 ms (52.239–53.161 ms), 500 pages median 121.109 ms (119.785–121.903 ms), and 1,000 pages median 305.411 ms (304.378–307.753 ms). After replacing title-by-page matching with one Aho-Corasick title matcher and tag all-pairs scans with tag-indexed candidate sets: 250 pages median 44.848 ms (44.701–45.897 ms), 500 pages median 90.117 ms (89.841–90.875 ms), and 1,000 pages median 179.927 ms (178.569–180.300 ms). Median reductions were 14.3%, 25.6%, and 41.1%, respectively. This sparse-graph benchmark shows the removed unnecessary quadratic scans; dense shared-tag graphs still require work proportional to the number of emitted edges, and this is not evidence of petabyte-scale capacity.


A second end-to-end local comparison included `get_all_wiki_pages()` catalog discovery and parsing as well as graph construction. It used the same Python 3.15.2 runtime and fixture, five runs per size, and compared the pre-change module at Git HEAD to the working implementation in the same process. Results matched exactly (node and edge counts).

| Pages | Before samples (ms) | Before median | After samples (ms) | After median | Median change |
| ---: | --- | ---: | --- | ---: | ---: |
| 250 | 81.250, 79.963, 79.355, 79.537, 79.628 | 79.628 | 75.399, 73.446, 73.461, 73.070, 73.811 | 73.461 | -7.7% |
| 500 | 177.115, 174.897, 176.004, 178.090, 174.930 | 176.004 | 149.519, 146.161, 145.857, 146.387, 146.410 | 146.387 | -16.8% |
| 1,000 | 415.460, 413.122, 420.813, 413.789, 414.554 | 414.554 | 292.163, 292.714, 292.054, 292.758, 292.972 | 292.714 | -29.4% |

These local temporary-filesystem measurements are not NAS, concurrent multi-user, production, or petabyte-scale tests.

### Matrix SQLite shard connection configuration: 2026-12-06

Each indexed document configures its shard connection with five SQLite PRAGMAs. The old async path awaited five separate `aiosqlite.execute()` calls; it now sends one `executescript()` containing the same five PRAGMAs, preserving values and order. On Python 3.15.2, seven runs each configured one temporary SQLite connection 500 times. Before samples: 32.094, 30.743, 33.902, 31.175, 34.267, 32.026, and 30.674 ms (32.026 ms median). Batched samples: 7.761, 8.135, 7.349, 7.924, 7.139, 6.616, and 7.402 ms (7.402 ms median), a 76.9% lower time for this PRAGMA-only workload. A regression test verifies that WAL, synchronous=FULL, mmap_size, busy_timeout, and wal_autocheckpoint retain their configured values. This microbenchmark excludes connection creation, schema setup, content writes, NAS latency, and concurrent load.

### Matrix reindex SQL round trips: 2026-12-06

Reindexing previously selected the existing rowid, deleted its FTS row, deleted and reinserted the `docs` row, then selected the new rowid. The worker now deletes any prior FTS row with a subquery and uses `INSERT ... ON CONFLICT DO UPDATE ... RETURNING rowid` to update the existing `docs` row in place. A synthetic Python 3.15.2/aiosqlite benchmark performed 900 reindexes over 300 document IDs (three versions per document), checking exact final counts and that only the latest FTS content remained searchable. First paired batch: old samples 122.437, 141.495, 139.578, 140.142, 138.377, 136.428, 118.199 ms (138.377 ms median); new samples 104.063, 110.984, 107.982, 105.002, 102.519, 112.844, 121.382 ms (107.982 ms median), 22.0% lower. Repeat batch: old 115.463, 118.149, 115.542, 114.806, 111.141, 113.226, 112.523 ms (114.806 ms median); new 86.103, 87.785, 88.518, 100.015, 95.702, 93.723, 85.582 ms (88.518 ms median), 22.9% lower. This isolates SQLite reindex statements on one local connection; it excludes per-document connection setup, registry writes, NAS latency, full content parsing, and concurrent load.

### Similar-page detection token cache: 2026-12-06

On Python 3.15.2, a synthetic local wiki with 1,500 OKF Markdown concepts (each with title, two tags, and a repeated 14-sentence body) was checked using the same query and Jaccard threshold. Seven baseline runs with `tracemalloc` enabled measured 454.774, 454.186, 459.484, 445.229, 445.260, 445.030, and 444.463 ms (445.260 ms median). Each candidate page was fully read, parsed, and tokenized on every duplicate check.

The updated implementation caches only title and normalized token sets, with a 64 MiB approximate process-wide LRU bound and invalidation on device, inode, modification time, change time, or size changes. In a separate same-shape run, cold fill took 458.303 ms; seven warm calls took 15.736, 15.004, 14.807, 14.889, 14.816, 14.827, and 14.854 ms (14.854 ms median). Thus the warm median was 96.7% lower than the prior repeated full parse/tokenization median. Both paths returned the same zero-match result for this query. The warmed cache held 1,500 entries and about 2.95 MB of traced Python allocations (3.30 MB traced peak); baseline peak was about 0.74 MB. This trades bounded resident memory for lower repeated CPU and body-read work. A cold request remains a full scan, and each call still enumerates page files and stats their metadata.

This is a local synthetic duplicate-check microbenchmark, not a production, NAS, concurrency, or petabyte-scale measurement. The current directory-per-page storage and per-call catalog walk remain linear and are unsuitable as evidence of petabyte readiness. Reproduce with 1,500 files named `page-0000.md`…`page-1499.md`, identical generated frontmatter and the repeated body pattern used by the benchmark; run one cold `find_similar_pages` call followed by seven warm calls under Python 3.15.2 with `tracemalloc` enabled.
