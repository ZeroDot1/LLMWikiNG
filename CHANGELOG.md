# Changelog

All notable changes to LLMWikiNG are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
LLMWikiNG follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- Clamped `okf_context_pack` (`max_tokens <= 64,000`, `limit <= 64`) and `okf_matrix_search` (`limit <= 200`) in `backend/api/routes/mcp.py`, switched `estimate_context_tokens` to `finditer` (avoiding list allocation), and added German umlaut support in MAGMA intent patterns (`backend/services/magma_retrieval.py`).
- Bounded `WikiCache` with LRU `max_entries` eviction (`backend/services/cache.py`), capped `rate_limit._failures` to `MAX_TRACKED_IPS` (`backend/services/rate_limit.py`), capped per-page analytics reads to 512 KiB (`backend/services/analytics.py`), streamed SHA-256 hashing (`backend/services/quality.py`), lowered default similarity cache cap to 32 MiB, and tightened `okf._parse_timestamp_string` `lru_cache` to 1024 to prevent RAM growth.
- Guarded server backup creation and deletion (`backend/services/backup.py`) with `threading.Lock()` for free-threaded Python 3.15.
- Guarded SMTP config load/save (`backend/services/email_sender.py`) and page history snapshot save/pruning (`backend/services/history.py`) with `threading.Lock()` for free-threaded Python 3.15.
- Validated resolved export paths in `backend/services/export.py` to remain inside `EXPORT_DIR`.
- Attached the 3D neural network background canvas directly to `document.body` (`z-index: 0`) with `main, footer` at `z-index: 1` (`?v=3.3.1.8-11`) so all content remains visible and interactive across every page.
- Replaced `overflow-x: hidden` with `overflow-x: clip` and tightened mobile header button sizing (`?v=3.3.1.8-5`) so the fixed top bar stays pinned and fits small screens without horizontal scrolling.
- Added `pythonpath = .` to `pytest.ini` (and `pyproject.toml`) so `pytest` resolves `scripts.*` imports without requiring manual `PYTHONPATH=.`.

### Changed
- Rebuilt the website background as a scientific-style 3D neural fly-through on all pages, modelled on confocal/Brainbow fluorescence microscopy: pre-rendered pyramidal and stellate neurons with branching dendrites, dendritic spines, nucleus and nucleolus (`site/js/neuron-sprites.js`), myelinated axons with nodes of Ranvier, depth of field, tissue light scattering, additive fluorescence, calcium-imaging-style action potentials, extracellular particles and a lens vignette; pauses when the tab is hidden and respects `prefers-reduced-motion` (`site/js/graph-canvas.js`, `?v=3.3.1.8-17`).
- Unified 5-link desktop and mobile navigation (`Home`, `Features`, `CLI & MCP`, `Quickstart`, `Changelog`) and neon header/card animations across all website pages.
- Bumped cache-busting query parameters (`?v=3.3.1.8-2`) across all website pages and ES modules.
- Changelog viewer (`site/js/changelog.js`) now fetches `CHANGELOG.md` directly from `raw.githubusercontent.com` (`main`) with cache-busting instead of using a redundant `site/CHANGELOG.md` copy.

## [3.3.1.8] - 2026-12-26

### Added
- Bilingual (EN/DE) OLED Darktheme multi-page project website (`site/index.html`, `site/features.html`, `site/interfaces.html`, `site/changelog.html`) deployed to GitHub Pages with interactive MAGMA Knowledge Graph canvas, 64 MCP tools reference, REST API tab, filterable native JS 2025 Markdown changelog viewer, `llms.txt`, `robots.txt`, `sitemap.xml`, JSON-LD, and English Open Graph social preview images.
- 16 standalone `256x256` SVG icon files under `site/assets/icons/` and `static/icons/`.
- Enforced `PYTHON_GIL=0` in `run.py` for direct free-threaded Python 3.15 execution.

### Changed
- Scaled `_readiness_workers` `ThreadPoolExecutor` in `backend/services/status.py` with `os.cpu_count()` for better free-threaded concurrency.
- Removed all Unicode emojis across 70+ project files (`site/`, `templates/`, `backend/`, `lang/`, `scripts/`, `tools/`, `README.md`, `CHANGELOG.md`) and replaced UI icons with accessible SVGs.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- Updated `_extract_ingested_page_slug` in `backend/api/routes/mcp.py` to match `[OK] Wiki-Seite:` CLI output.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- Changed the dashboard's “Show all” link for recently updated pages to a bounded, cursor-paginated listing with each page's short description. The prior link opened the full all-wikis graph view, which rebuilt graph data, reread page bodies for tags, and rendered every page in one response.
- Moved the scheduled GitHub traffic archive from an unpinned synchronous Python 3.x inline script to a tested asynchronous script running under free-threaded CPython 3.15.
- Converted the interactive API ingest client and raw duplicate cleanup utility to async HTTP; the cleanup utility now requires explicit `--apply` and environment based credentials.
- Offloaded configuration/key reads and the wiki filesystem diagnostic in the remaining async maintenance entry points; secret values are no longer printed by the remote MCP updater.
- Moved Matrix bootstrap scans/document reads and OKF migration file operations to bounded worker threads, and added Python 3.15 Free-Threaded runtime gates to standalone maintenance CLIs.
- Replaced remaining hardcoded UI strings in `all_wikis.html`, `status.html`, `search.html`, and the `settings.html` security modal with `de.json`/`en.json` translation keys.

### Changed
- Parallelize cold duplicate-page similarity scans over large wikis with a bounded four-thread pool while preserving match ordering; record cold and warm CPython 3.15t measurements and limits.
- Verify during Docker image construction that CPython 3.15t and the application route imports keep the GIL disabled; put the verified virtualenv first on `PATH` and reject invalid runtimes before starting Tailscale.
- Render HTML error pages and resolve 500 page translations through the bounded worker pool.
- Made application health/PWA endpoints async, moved the admin update-check HTTP fallback off the event loop, and locked wiki-page deletion around its existence check and unlink.
- Stop and join filesystem watcher threads during ASGI shutdown through the bounded worker pool; move async-task error-log writes off the event loop.
- Aligned MCP transport tests with the seven-tool on-demand core and exercised specialized tools through discovery and dispatch.
- Moved the remaining MCP Tailscale configuration reads into the bounded worker pool.
- Offloaded MCP wiki checks and ingest roots, moved all-wiki sync catalog reads to workers, and bounded search usage writes through the worker pool.
- Moved ASGI lifespan filesystem/configuration work into the bounded worker pool and read startup wiki/config snapshots concurrently.
- Added automatic 10 MiB size-based rotation (`error.log` -> `error.log.1`) in `backend/services/errorlog.py`.
- Precomputed Bloom-filter bit positions once per query in `prune_shards` instead of re-hashing terms for every shard.
- Batched per-candidate path resolution, stat, file read, and OKF frontmatter parsing in `pack_context_for_query` into a single bounded worker call.
- Moved Matrix sync wiki-root resolution and bounded context-pack path/frontmatter work off the event loop.
- Swapped wiki page content on normal clicks and browser Back/Forward, including when hover prefetch did not finish, while preserving the all-HTML hover prefetch scope.
- Offloaded Tailscale binary and certificate checks, ran independent status commands concurrently, and serialized serve-config writes.
- Serialized Tailscale JSON configuration reads and writes, merged concurrent updates atomically, and moved REST configuration I/O off the event loop.
- Resolved the editor's target wiki directory in the worker pool before writing a page.
- Offloaded remaining source-review, ingest, search, sync-catalog, update-check, and editor WebUI storage and file reads from the event loop.
- Moved WebUI page-history reads and wiki-asset path validation into the bounded worker pool.
- Moved WebUI wiki-management authentication and ingest/delete path resolution off the event loop.
- Moved syntax-highlighting and AI settings POST authentication and configuration writes into the bounded worker pool.
- Reused the authenticated administrator snapshot in settings POST actions and moved translation loads and restart environment checks off the event loop.
- Moved the settings POST page's lint, configuration and account reads, and template rendering into one bounded worker task; SMTP configuration saves now run there too.
- Prefetched internal HTML links across the WebUI on hover, using browser document speculation where supported and bounded in-memory page swaps for same-wiki navigation.
- Deferred layout for offscreen wiki sections, tables, and code blocks with `content-visibility: auto` and an intrinsic-size estimate.
- Moved remaining pending, ingest, search, and briefing WebUI rendering work into the bounded worker pool.
- Moved the About page's package-version and Matrix-shard reads into one worker task.
- Continued the backend async conversion across WebUI, REST API, MCP, Matrix, authentication, and blocking service paths; synchronous filesystem and service work in converted routes runs through the bounded worker pool.
- Serialized wiki creation, rename, and deletion across WebUI, REST API, and MCP with the shared catalog lock so concurrent requests cannot interleave directory and metadata changes within one process.
- Moved remaining REST wiki-existence checks into the bounded worker pool and avoided creating a wiki directory while preparing ingest processing.
- Corrected direct REST ingest validation so an unknown wiki returns 404 without creating a directory.
- Read independent Matrix statistics concurrently and protected indexer counters when free-threaded workers read them.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- Enforced the last-administrator deletion rule inside the locked user store, including concurrent WebUI, REST API, and MCP requests.
- Enforced active-administrator retention and unique usernames inside the locked user-update transaction.
- Prevented wiki existence checks in WebUI update and delete paths from creating missing wiki directories; preserved unrelated catalog entries and the original creation timestamp during wiki rename.

## [3.3.1.7] - 2026-12-10

### Changed
- Updated application, frontend, Docker Compose, startup, CLI, documentation, and prompt version metadata to 3.3.1.7.
- Corrected Docker self-update guidance: after updating application files inside a container, users must deploy the updated image and recreate the container because restarting the old container continues using its original image. Added the notice to both update screens, CLI output, and deployment documentation.

## [3.3.1.5] - 2026-12-10

### Changed
- Added a configurable five-hour default Matrix RAM-cache TTL, bounded result/path/Bloom caches, periodic eviction, and an authenticated WebUI control to inspect and flush retained cache entries.
- Added recall-safe Bloom filters for Matrix shard pruning, plus a bounded startup backfill for existing shards. Missing, stale, corrupt, or unsafe metadata always falls back to searching the shard; query terms are never filtered out.
- Serialized sidecar backfills with index writes and deletes, exposed progress in the Matrix stats API and settings UI, and verified the rollout with the 25-query MCP live series.
- Documented measured limits: selective queries prune shards, but common-term and all-wiki searches can remain slow; local GIL-enabled Python did not exercise free-threading, and tag bitmaps were rejected after a slower comparison.
- Completed the cross-layer Matrix search optimization for the WebUI, REST API, and MCP, including bounded context packing and configurable result budgets.
- Kept async search paths responsive by moving configuration reads off the event loop and aligned MCP prompt defaults with server settings.
- Updated version metadata and release references consistently to 3.3.1.5.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- Corrected integration-test setup for localized MAGMA relation headings and source-review wiki-catalog cache invalidation.

### Changed
- Completed the OKF v0.3 consumer path across YAML parsing, concept discovery, nested links/assets, path-field graph edges, Web UI/REST/MCP reads, lint, search, tags, sync, and export. Existing v0.2 and unversioned bundles retain the specification's permitted path-field fallback.
- Aligned frontmatter resolution with YAML 1.2 Core by treating timestamps as strings unless explicitly tagged; corrected trust assessment so verification events are current only when generated metadata is absent or has a valid timestamp no later than the event.
- Corrected the English and German product introductions to identify OKF v0.3.
- Attested Computation pages now show contract readiness and explicitly state that LLMWikiNG did not execute or attest a run. Runtime receipt and attester protocols remain outside OKF v0.3's specified scope.
- Updated current OKF guidance and examples to v0.3 in the README, product help, system prompt, and MCP integration guide.
- Documented a weekly five-page human source spot-check as a separate measure of factual agreement; it is explicitly not presented as an automated lint result or corpus-wide error rate.
- Repeated a paired, warmed local synthetic context-pack benchmark on Python 3.15.2 (250 pages, 30 runs, local-search fallback): the pre-optimization implementation at `d02187e` measured 13.123 ms median / 15.717 ms p95 and 0.913 MiB one-call `tracemalloc` peak; the bounded implementation measured 6.130 ms / 8.426 ms and 0.272 MiB (53.3% lower median latency). This is not a production, NAS, concurrency, or large-corpus capacity result.

### Added
- Added a persisted daily all-wiki structural and source-freshness audit, run by a leased background worker and exposed in the Web UI, REST API, and MCP. It reports stale/orphan/link/source-date signals; it explicitly does not claim semantic contradiction detection.
- Added a bounded, source-attributed context packer using Matrix/FTS retrieval, available to REST clients, MCP agents, and the post-ingest Web UI. It avoids full-graph construction and duplicate corpus scans; if Matrix shards are unavailable, the existing local-search fallback can still scan the selected wiki. Context-budget trimming preserves source provenance, and the UI provides a review prompt for evidence-backed updates and reciprocal links without silently rewriting existing pages.
- Extended ingest-agent guidance to inspect related concepts after source capture, preserve dated disagreements, and use the existing stale-source, orphan-link, claim-review, and weekly spot-check workflows. Automated freshness signals are documented as advisories, not factual verification. An earlier 20-run local synthetic benchmark (Python 3.15.2, 250 pages, empty Matrix shard using text fallback) measured hybrid retrieval at 14.516 ms median / 15.069 ms p95 and context packing at 17.834 ms / 19.195 ms; it was not a production or concurrency benchmark.
- Added an asynchronous weekly five-page claim/source sample across WebUI, REST, and MCP, with persistent results, a copyable agent prompt and visible accuracy warning, bounded-memory selection, and automatic Claim review creation for newly observed unflagged mismatches.
- Added an auditable, cross-wiki queue for reported claim/source discrepancies in the Web UI, REST API, and MCP. Agents can correct or qualify a claim only after reading its original evidence, updating and rereading the page, and recording the supporting source IDs; unresolved conflicts remain open for human review.
- Added `/sources-review` agent guidance and extended ingestion prompts to compare generated claims with their archived originals. The workflow records agent actions without presenting them as human verification.

## [3.3.1.0] - 2026-12-07

### Added
- Added a cross-wiki missing-source report with paginated REST API, MCP, and WebUI editing; pages can retain multiple source records in OKF metadata and a distinct final citation section.
- The browser editor now exposes source records directly, and uploaded originals are archived once and cited from every generated chunk.
- Added MCP and OpenCode agent workflows for text, file, and URL ingestion, plus a paginated all-wiki source audit and evidence-based citation repair prompt.
- Added `Server-Timing` response headers to distinguish application response time from browser/network/render delays during performance investigations.
- Added a human-readable OKF v0.3 knowledge-signals panel and machine-readable assessment fields in REST and MCP reads.
- Added `/wiki/all/` and `/wiki/all/<slug>` views with live filtering, multi-graph statistics, and Matrix health status.
- Added accessible shared navigation, syntax highlighting for Pygments and fallback code blocks, and MAGMA graph traversal controls.
- Added MCP usage and statistics endpoints and dashboard views.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- Ingested pages now include source metadata, a readable final source section, and a consistent UTC ingestion timestamp. Agent instructions prohibit fabricated citations and require clear, source-language summaries.
- MCP ingest results now report the generated page slug and archive resource, and pending-source processing reports each resulting page for follow-up verification.
- CLI ingestion now creates tags when callers provide none and uses a readable extractive summary when no model summary is available; page descriptions are derived from the summary.
- Fixed syntax highlighting when Pygments produces no token spans, nested OKF bundle links, and cross-wiki page routing.
- Excluded invalid concepts from normal catalogs and Matrix indexing, prevented stale or transiently missing pages from corrupting Matrix, and blocked external symlinks in wiki scans.
- Removed authenticated navigation and wiki metadata from anonymous login and registration pages; corrected the container health check to use the public login route.
- Fixed stale sync status and prevented base WebUI context creation from creating placeholder wiki directories.
- Shared WebUI rendering caches configuration and language discovery briefly, while configuration writes invalidate the cache immediately.

### Changed
- Reduced anonymous login page requests by withholding authenticated-only navigation styles and JavaScript modules.
- Removed recursive per-wiki statistics walks from WebUI navigation and rendered sync-status badges from cache while a bounded worker refreshes stale values; a synthetic 8-wiki/4,000-file metadata lookup measured 0.033 ms median vs 22.727 ms with recursive counts.
- Built the raw-source lookup index once per pending-ingest scan instead of rescanning every wiki page for each raw file; a synthetic 250-raw/1,000-page fixture measured 5.631 ms median after versus 998.539 ms before (about 177× faster).
- Cached OKF page similarity tokens with bounded memory and filesystem-signature invalidation; a 1,500-page local fixture measured 14.854 ms warm median versus 445.260 ms before, with higher bounded resident memory.
- Calculated OKF v0.3 trust, lifecycle, freshness, and supersession signals consistently in WebUI, REST page reads, and MCP concept reads.
- Kept the application on Python **3.15+** and taught updates from Python 3.14 containers to bootstrap a Python 3.15 runtime before replacing application files.
- Bounded Matrix indexing buffers and applied async backpressure to sync, watcher, MCP, and API producers; moved tag-autocomplete index scans off the event loop.
- Improved OKF v0.3 compatibility across concept discovery, metadata parsing, lifecycle preservation, bundle indexes, and scalar/list field handling. The full semantic compatibility audit remains in progress.
- Reduced large-page catalog reads by using bounded frontmatter previews, built automatic tag indexes during the existing sync scan, and cached/parallelized per-wiki API health checks.
- Kept new concepts on OKF v0.3 metadata across WebUI, REST API, and MCP write paths.
- Generated readable Markdown summaries for imported pages and grouped long wiki indexes to make large collections easier to browse.
- Improved shared template accessibility with localized skip links, named search/navigation landmarks, labeled controls, a keyboard-operable mobile navigation drawer, and mobile-safe shared content styling.
- Improved responsive layout and chart descriptions in the standalone traffic dashboard, and increased light-theme contrast for audit action badges.
- Reduced Matrix search fan-out to shards belonging to the requested wikis, reused one FTS query plan per search, and replaced per-shard task batches with a fixed worker pool. SQLite reads run in the shared bounded blocking-I/O pool.
- Updated application and package metadata, Docker Compose, startup fallbacks, README, and release instructions to **3.3.1.0**.
- Upgraded runtime & container baseline to **Python 3.15+** (`pyproject.toml`, `Dockerfile` using `python:3.15-slim`, `PYTHONUTF8=1`, `PYTHONDONTWRITEBYTECODE=1`).
- Modernized Python codebase for Python 3.15 (PEP 649/749 native deferred annotations, PEP 758 parentless `except A, B:`, `datetime.UTC`, `pathlib.Path.walk()`, `contextlib.closing` for `sqlite3`, `tarfile.extractall(..., filter="data")`, `asyncio.get_running_loop()`).

## [3.3.0.5 Beta] - 2026-12-06

### Changed
- Set the application release to **3.3.0.5 Beta**, using PEP 440 and npm-compatible prerelease metadata and a `v3.3.0.5-beta` Git tag.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- Fixed update checks that treated normal `git fetch` progress output as part of the remote version.
- Kept `GITHUB_TOKEN` out of persistent Git remote configuration by using a transient HTTP authorization header.

## [3.3.0] - 2026-12-04

### Added
- Implemented MAGMA-inspired Multi-Graph architecture (`temporal`, `causal`, `entity`, `semantic`) in `backend/services/graph.py` (`build_multi_graph`).
- Added `backend/services/magma_retrieval.py` with intent-aware query routing (`WHY`, `WHEN`, `ENTITY`, `SEMANTIC`), temporal window extraction, multi-hop topological traversal, RRF fusion, page-level relation lookup (`get_page_magma_relations`), and context synthesis (`synthesize_magma_context`).
- Added `GET /LLMWikiNG/api/v1/wikis/{wiki}/graph/multi` and enabled `magma=True` by default on `/api/v1/search` and `/api/v1/wikis/{wiki}/search`.
- Enriched Matrix SQLite FTS5 search (`MatrixSearcher`) with `updated_at`/`timestamp` and `doc_type` metadata plus MAGMA context in `/api/v1/matrix/search`.
- Updated Web UI search (`/search`), wiki page view (`/wiki/{wiki}/{slug}`), and graph view (`/graph`) with MAGMA intent badges, relational context panels, and color-coded multi-graph relation filters.
- Added `pypdf` fallback for PDF text extraction in `wiki.sh`.
- Added MCP prompts `/matrix-search` and `/matrix-ingest` (48 prompts total).

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- Fixed `okf_graph` node type and edge endpoint (`from`/`to`) mapping and included relation types.
- Fixed `okf_list_mcp_keys`, `okf_create_mcp_key`, and `okf_delete_mcp_key` to expose full IDs and support prefix matching.
- Added path traversal validation in `okf_delete_page` and `okf_export_page`.
- Fixed cross-wiki URL generation in `build_graph_data_all()` using `wiki_slug` and added `wiki` parameter alias in `okf_matrix_ingest`.
- Fixed natural-language search fallback in Web UI `/search` when exact phrase matching returns zero hits.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- Restored MCP HTTP and SSE transports with Python SDK 2.x while retaining SDK 1.x compatibility.
- Fixed wiki renaming, blocked unsafe/protected MCP page writes, and applied automatic tags to MCP concept writes.
- Enforced user roles in addition to tool allowlists and assigned all 50 tools to permission groups.
- Corrected generated-key copy controls, client endpoint examples, OpenCode authentication headers, and key-reveal CSRF headers.
- Fixed cross-wiki and tag-filter fallback searches and stopped synchronization tools from reporting failed index updates as successful.
- Added the EPUB extraction dependency, respected book spine order, removed script/style content, and fixed paragraph breaks.
- Added PDF text-extraction support to the Docker image.
- Passed book titles as data to the ingest cleaner and serialized titles safely for YAML.

### Tests
- Added real HTTP coverage for every registered tool and every prompt, plus an actual SDK SSE connection.
- Added regressions for page lifecycle, automatic tags, user roles, invalid paths, wiki renaming, failed syncs, and EPUB extraction.
- Isolated backup, tag, usage, SMTP, and WebUI test data and waited for background sync completion before fixture teardown.
- Verified the complete suite with MCP SDK 2.0.0: 720 tests passed. MCP transport and tool regressions also run with SDK 1.30.0; external update, restore, and Tailscale operations use isolated test conditions.

## [3.2.3] - 2026-10-08

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- Matrix search applies wiki and tag filters before limiting results and honors requested limits above ten matches per shard.
- Matrix registry identities include the wiki ID, so equal page IDs in separate wikis cannot overwrite or delete one another; legacy registries migrate without dropping existing rows.
- Wiki existence checks reject unknown targets without creating directories, and the REST search fallback runs outside the event loop.
- Storage locks preserve the original I/O exception instead of attempting to enter a failed write operation twice.
- The browser editor blocks reads outside the selected wiki or raw-source directory, including escaped symbolic links.
- Cache entries are scoped to their data directory, preventing reuse across different wiki roots.
- Requesting a background synchronization immediately invalidates derived wiki data, the combined knowledge graph, and the status snapshot.
- Broken relative Markdown links are reported by lint checks, and cross-wiki search consistently resolves wiki slugs instead of display names.
- Matrix shard searches finalize outstanding SQLite tasks before event-loop shutdown.
- Recoverable failures in linting, analytics, Matrix statistics, and synchronization are handled narrowly or logged instead of being silently discarded.
- WebUI backup creation, restore, deletion, and downloads now require administrator authorization; mutating backup actions also require CSRF protection.
- WebUI and REST backup restores preserve the current administrator password hash.
- The browser editor and ingest screen reject unknown wiki slugs instead of creating directories implicitly.
- Sensitive settings requests use CSRF protection and respect a configured base path.

### Changed
- The status dashboard reuses a short-lived per-wiki snapshot for expensive health data.
- Lint backlinks are calculated in linear time and markdown is loaded only once per lint run.
- Cache hits no longer recursively scan wiki files; writers invalidate affected entries and TTL remains a direct-edit safety net.
- Wiki analytics are cached and invalidated after synchronization.
- Raw-source checks in the browser search are explicit and bounded to protect normal search latency.
- Matrix rebuild file discovery and reads run outside the server event loop.

### Tests
- All tests isolate application data, MCP credentials, and Matrix shards in temporary project directories.
- MCP authentication assertions now verify an actual successful response without leaking a streaming request thread.
- Syntax checks include nested settings templates, and storage regression coverage exercises failed writes and subsequent lock acquisition.
- Complete regression suite: 649 tests passed.

## [3.2.2] - 2026-09-19

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- Wiki management in the WebUI now sends the session CSRF token for create, edit, and delete operations.
- Legacy session endpoints for wiki management now require administrator privileges and CSRF validation.
- REST API wiki deletions are recorded in the audit log.

## [3.2.1] - 2026-09-19

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- The browser editor now retains the selected wiki when saving a page, preventing multi-wiki edits from being written to the default wiki.

## [3.2.0] - 2026-09-19

### Added
- Source freshness tracking records a local SHA-256 fingerprint for ingested raw sources and reports changed sources in the lint view and system health endpoint.
- Duplicate safeguards identify highly similar pages before a WebUI, REST API, or MCP write creates a new page; clients can explicitly override after review.
- Privacy-preserving local usage statistics aggregate page reads by channel without storing queries or page content. They are available in the WebUI status view and REST API.
- Readiness checks now combine synchronization state, lint results, changed sources, OKF issues, and broken references across all wikis.

## [3.1.3] - 2026-09-19

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- Wiki creation through the WebUI settings endpoint now validates without creating a directory and correctly persists wiki metadata.
- REST API and MCP-created wikis now include an immediately usable OKF v0.2 `index.md` and `log.md` scaffold.
- Requests targeting unknown wikis through the REST API or MCP no longer create empty wiki directories.
- About-page metadata now consistently reports OKF v0.2 and the current MCP tool count.

### Changed
- Added regression coverage for WebUI, API, and MCP wiki-creation flows.

## [3.1.2] - 2026-09-19

### Added
- EPUB- und PDF-Ingest über WebUI, REST API und MCP (`okf_ingest_file`).

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- Ingest-Pipeline extrahiert Buchinhalte vor Bereinigung, Chunking, Tags und OKF-Seitenerzeugung.
- XSS-Risiken in dynamischen Frontend-Ausgaben für Tag-Autocomplete und Graph-Fehler behoben.
- Versionsangaben in Frontend-Metadaten und Startskript vereinheitlicht.

## [3.1.1] - 2026-09-19

### Changed
- **Per-user language preferences**: Authenticated users now store their language in their profile instead of relying on a shared global setting or browser cookies.
- **Dokumentation**: README and language documentation now describe profile-based language preferences.

## [3.1.0] - 2026-08-04

### Added
- **Settings-Tab „AI-Integration"**: Konfiguration des Ollama-Endpunkts (Host, Port, Modell, Benutzername, Passwort) sowie der Pfade zu `opencode`, `hermes` und `agy` direkt in den Einstellungen (`templates/settings/ai.html`, `static/css/ai.css`, `static/js/ai.js` als getrennte Dateien). Persistenz in `ai.config.json` am Projekt-Root; im Docker-Betrieb liegt die Datei in `data/` und ist jederzeit vom Admin über den Tab änderbar. Neues Backend-Modul `backend/services/ai_config.py` (Erkennung des Docker-Betriebs, `shutil.which`-Fallbacks mit `/usr/bin/*`-Defaults, Verschmelzen fehlender Schlüssel mit Defaults) sowie die Routen `GET /settings/ai-config/json` (inkl. Verfügbarkeits-Check der Tools) und `POST /settings/ai-config`.
- **API-Alias-Routen**: `GET /api/v1/wikis/{wiki}/search` (Matrix- und Fallback-Suche mit Wiki-Prüfung) und `POST /api/v1/wikis/{wiki}/sync` (Sync mit Neustart des Matrix-Indexers) ergänzt.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **MCP Streamable-HTTP-Transport nicht erreichbar** (`backend/main.py`): Der Endpunkt `/mcp/http` wurde durch den vorgelagerten SSE-Mount abgefangen und lieferte 404. Der Mount ist jetzt eine reguläre Route mit Pfadnormalisierung (`_McpHttpPathNormalize`), sodass `POST /mcp/http` ohne abschließenden Slash korrekt die MCP-App erreicht. Zusätzlich wird die unterdrückte Double-Response-Meldung des `ResponseGuard` nicht mehr in der Konsole ausgegeben.
- **Paralleles Lesen/Schreiben von JSON-Dateien** (`backend/core/storage.py`, `backend/core/config.py` sowie alle Aufrufer in `api/routes/{api,auth,pages}.py`, `services/{sync,tags,ai_config,email_sender,tailscale}.py`): Schreibvorgänge laufen jetzt atomar über eine temporäre Datei mit anschließendem `os.replace()`. Dadurch kann ein gleichzeitiger Lesevorgang keinen unvollständigen JSON-Inhalt mehr sehen (die `update_key_last_used`-Task schrieb `api_keys.json` nach jeder Anfrage neu; ein parallel lesender Request konnte einen leeren Inhalt verarbeiten und den Key als ungültig ablehnen).
- **Matrix-Indexer: verwaiste Worker-Tasks bei Sync/Ingest** (`backend/services/wiki.py`, `backend/services/matrix_indexer.py`): Der Indexer wird nach `do_matrix_sync_async` jetzt in `finally` gestoppt; `stop()` bricht den Worker bei Timeout explizit ab und `_write_worker` beendet sich sauber bei Abbruch, sodass keine hängenden Tasks mehr zurückbleiben.
- **Ingest in falsches Wiki** (`wiki.sh`): Das gesetzte `WIKI_DIR` wurde von einem Fallback überschrieben; jetzt gilt die gesetzte Variable, andernfalls wird aus dem Slug abgeleitet.
- **Tailscale-Konfiguration** (`backend/services/tailscale.py`): `serve.json` wird ebenfalls atomar geschrieben.
- **Matrix-Index: inkonsistente Wiki-Bezeichner** (`backend/services/sync.py`, `backend/api/routes/api.py`, `backend/api/routes/pages.py`): `run_sync_async` normalisiert den Wiki-Namen jetzt über `slugify_wiki`, und `POST /api/v1/system/sync` sowie die Such- und Sync-Pfade verwenden durchgängig die Slug-Werte statt der Anzeigenamen. Dadurch landeten Dokumente nicht mehr unter Index-IDs wie `Wissen`/`Technik`/`Natur`, während die Suche nur Slugs auflöste – Matrix-Suchen über alle Wikis lieferten sonst keine Treffer (Shard-IDs nicht gefunden).
- **Backup-Wiederherstellung: selbst-löschendes Temp-Verzeichnis** (`backend/services/backup.py`): `restore_backup_xz` legt das Entpack-Verzeichnis jetzt explizit außerhalb von `PROJECT_ROOT` an. Zeigte `TMPDIR` auf `data/` (z. B. Docker), wurde das Temp-Verzeichnis beim Löschen des Datenverzeichnisses während des Restores selbst mit entfernt. Der zuvor übersprungene Test `test_restore_backup` ist wieder aktiv.
- **HTTP 500 beim Speichern von Einstellungen** (`backend/api/routes/pages.py`): Beim Speichern der Einstellungen über die `settings_post`-Route fehlte die Übergabe von `ai_config` an die `render()`-Funktion, was zu einem `UndefinedError` in Jinja2 führte. `load_ai_config()` wird nun korrekt in den Render-Kontext übergeben.

### Changed
- **`clean_release.sh`**: Die AI-Konfiguration `ai.config.json` bleibt als Repository-Bestandteil erhalten und wird beim Release-Cleanup nicht mehr entfernt.

## [3.0.1] - 2026-08-04

### Added
- **Lizenz- & Autor-Hinweise in allen Quellcode-Dateien**: Alle Python-, JS-, CSS-, HTML-Template-, Shell-, YAML-, JSON-Dateien sowie `Dockerfile`, `.dockerignore` und `requirements.txt` enthalten jetzt einen einheitlichen AGPL-v3-Header (`Copyright (C) 2026 ZeroDot1`, `SPDX-License-Identifier: AGPL-3.0-or-later`). JSON-Dateien tragen einen `_license`-Block (bzw. `license`/`author`-Felder bei `package.json`). Wiki-Content (`wikis/`), Laufzeit-Daten, `node_modules` und generierte Dateien sind ausgenommen.
- **Zentrales Fehler-Logging** (`backend/services/errorlog.py`): Erfasst jetzt **jeden** Fehler app-weit in `data/error.log` — bisher wurden nur unbehandelte HTTP-Exceptions geloggt. Neu abgedeckt: unbehandelte asyncio-Task-Ausnahmen (Event-Loop-Handler), uncaught Exceptions in Haupt- und Neben-Threads (`sys.excepthook`/`threading.excepthook`), alle `logging.error`/`logging.exception`-Aufrufe (Matrix-Indexer, Watcher, Rebuild, uvicorn/starlette) sowie explizit bisher **verschluckte** Fehler im Background-Sync (`_run_bg_sync_loop` in `backend/services/sync.py`), im Matrix-Indexer-Worker (`_write_worker`), im Audit-Logging (`log_action`) und bei der Index-Regeneration im Lifespan. Der HTTP-500-Handler in `backend/main.py` nutzt nun das zentrale Modul. Schreibzugriffe sind thread-sicher und werfen nie.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Matrix-Indexer: fehlender `sys`-Import** (`backend/services/matrix_indexer.py`): `sys.exc_info()[1]` im `_write_worker`-Fehlerhandler erzeugte bei jedem fehlgeschlagenen Index-/Delete-Job einen `NameError`, weil `sys` nicht importiert war. Der eigentliche Fehler wurde dadurch still verschluckt und durch eine Sekundär-Exception ersetzt.
- **MatrixSearcher: Tag-Suche case-sensitiv** (`backend/services/matrix_searcher.py`): Tags aus der Suchanfrage (z. B. `#MyTag`, `tag:Österreich`) wurden nicht normalisiert, bevor sie mit den normalisierten Index-Tags (`mytag`, `oesterreich`) verglichen wurden. Tag-Filter-Suchen über die Matrix-Engine lieferten dadurch keine Treffer. Jetzt wird `normalize_tag()` auf Suchfilter angewendet.
- **SyncStatus.summary: Matrix-Fehler nie sichtbar** (`backend/services/sync.py`): Die `summary`-Property filterte die Matrix-Statuszeile mit `if self.matrix:`, sodass `matrix: err` nie angezeigt wurde – bei `self.matrix == False` fehlte die Zeile komplett, bei `True` war der Ternär-Ausdruck redundant.
- **search_wiki: `asyncio.run()` RuntimeError** (`backend/services/search.py`): Die synchrone Suchfunktion `search_wiki()` rief `asyncio.run()` direkt auf, was in FastAPI's bereits laufendem Event-Loop mit `RuntimeError: asyncio.run() cannot be called from a running event loop` scheiterte. Nutzt jetzt sicher einen separaten Thread mit eigenem Loop.
- **MatrixSearcher: redundanter Exception-Handler** (`backend/services/matrix_searcher.py`): `except Exception as exc: raise exc` in `_query_shard` entfernt – verursachte unnötige Stack-Tiefe in Tracebacks ohne funktionalen Mehrwert.
- **API Ingest Client: Port-Inkonsistenz** (`tools/api_ingest_client.py`): `DEFAULT_SERVER` nutzte Port 8081, obwohl die App auf Port 8080 läuft (in `run.py`, `Dockerfile`, `docker-compose.yml`). Korrigiert auf 8080.
- **Storage**: Behoben: Reentrant File-Lock-Deadlock bei Speicher-Schreibvorgängen (`backend/core/storage.py`).

### Changed
- **QMD-Reste vollständig bereinigt**: Alle verbliebenen Referenzen auf die in v3.0.0 entfernte `qmd-cli` wurden aus dem Projekt entfernt:
  - `.gitignore`: `# qmd (lokale Such-Indizes & Cache)` / `.qmd/` → Matrix-Kommentar.
  - `wiki/log.md`: Init-Eintrag „qmd-Integration" → „Matrix-Integration".
  - `wikis/main/log.md`: Historische `qmd: ok`-Sync-Einträge durch `matrix: ok` ersetzt und dedupliziert.



## [3.0.0] - 2026-08-03


### Added
- **Projekt Matrix – Persistente Volltextsuche** (`backend/services/matrix_indexer.py`, `backend/services/matrix_searcher.py`, `backend/api/routes/matrix.py`):
  - **SQLite-Shard-Architektur**: Dokumente werden über `MD5(wiki::doc_id) % 256` auf `<wiki>_shard_NNN.db`-Dateien unter `data/matrix/` verteilt, zentral registriert in `data/matrix/registry.db` (`doc_registry`). NAS-sichere Pragmas (WAL, `synchronous=FULL`, `busy_timeout=5000`) und ein sequentieller `asyncio`-Write-Worker verhindern Korruption auf Netzlaufwerken.
  - **FTS5-Volltextindex** mit `snippet()`-Hervorhebung (`<mark>`) und `bm25()`-Ranking; Features über Feature-Flag `enable_matrix` (Default: aus).
  - **Neue REST-Endpunkte** unter `${BASE}/api/v1/matrix`: `GET/POST /search`, `POST /ingest`, `POST /ingest/bulk`, `DELETE /document/{wiki_id}/{doc_id}`, `GET /stats`, `GET /health`, `POST /rebuild?wiki_id=all`, `POST /prune` (entfernt verwaiste Registry-Einträge).
  - **Neue MCP-Tools**: `okf_matrix_search` (Wiki-Lesegruppe) und `okf_matrix_ingest` (Wiki-Schreibgruppe).
  - **Watcher-Integration**: Änderungen an `.md`-Dateien werden direkt in den Matrix-Index überführt (`_index_changed_file`); Delta-Sync `do_matrix_sync_async()` in `services/sync.py` ist der einzige Sync-Pfad.
  - **Frontend**: Settings-Tab „[FAST] Matrix" (`templates/settings/matrix.html`) mit Stats, Rebuild-Progress und Health-Badge; `matrix-search-info`-Leiste und Source-Badge in `search.html`; Dashboard-Karte „Matrix-Index-Status" in `index.html`.
  - **Bootstrapping**: `scripts/bootstrap_matrix.py` (via `./wiki.sh matrix-rebuild`) baut den Index vollständig auf.
- **MCP-Server: Benutzer-Bearbeitung & Tailscale-Tools** (`backend/api/routes/mcp.py`, `backend/core/config.py`):
  - **Neues Tool `okf_update_user`** — bearbeitet Systembenutzer (Name, Passwort, Rolle, Aktivstatus) mit Schutz vor Selbst-Deaktivierung, Selbst-Degradierung und Entfernung des letzten Admins. Neuer Slash-Command `/user-edit`. Die Tools `okf_list_users`, `okf_create_user` und `okf_delete_user` wurden defensiv gehärtet (`.get()`-Zugriffe, ID-Ausgabe, `user_create`/`user_delete` Audit-Log).
  - **Neue Tool-Gruppe „Tailscale & Funnel"** (`tailscale_admin` in `MCP_TOOL_GROUPS`) mit 6 neuen Tools + Slash-Commands: `okf_tailscale_status` (`/tailscale-status`), `okf_tailscale_save` (`/tailscale-save`), `okf_tailscale_setup` (`/tailscale-setup`), `okf_tailscale_apply` (`/tailscale-apply`), `okf_tailscale_cert` (`/tailscale-cert`), `okf_tailscale_reset` (`/tailscale-reset`). Jetzt insgesamt **49 MCP-Tools und 46 Slash-Commands**.
  - **Dokumentation aktualisiert**: `skills/SKILL.md`, `README.md`, `templates/about.html`, `templates/about_de.html`, `templates/docs.html`, `templates/docs_de.html`, `wikis/main/mcp-server-integration.md`, `.opencode/command/*` (7 neue Slash-Command-Dateien: `user-edit`, `tailscale-status`, `tailscale-save`, `tailscale-setup`, `tailscale-apply`, `tailscale-cert`, `tailscale-reset`). MCP-URL in `opencode.json`/`update_remote_mcp.py` auf die Tailscale-Funnel-Domain umgestellt.
  - **i18n** (`lang/de.json`, `lang/en.json`): Neue Schlüssel `settings.mcp_group_tailscale`, `settings.prompt_user_edit_desc` sowie `settings.prompt_tailscale_{status,save,setup,apply,cert,reset}_desc`.

### Changed
- **qmd-CLI vollständig entfernt**: Die externe `qmd-cli` (Such- und Embedding-Binary) wurde aus dem gesamten Projekt entfernt — Dockerfile, `wiki.sh`, `tools/`, Health-Checks, Suche (`search.py`) und Sync (`sync.py`). Matrix (SQLite-FTS5-Shards) ist die einzige Such- und Sync-Engine; `local_search` dient als reiner Fallback. Die Deadlock-Fehlerquelle in `do_sync_async` (doppeltes Erwerben des Wiki-Locks) wurde beseitigt.
- **Docker/Compose**: `FROM python:3.17-slim`, neue Env-Variablen (`MATRIX_DATA_ROOT`, `MATRIX_SHARDS`, `MATRIX_MAX_CONCURRENT_READS`, `SQLITE_JOURNAL_MODE`, `SQLITE_SYNCHRONOUS`), erhöhte `ulimits.nofile`, Verzeichnis `data/matrix`; qmd-Cargo-Build entfernt.
- **`SyncStatus`**: Neues Feld `matrix`; `success` gilt bei `matrix UND index`.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Sync-System: `asyncio.TimeoutError`-Bug behoben** (`backend/services/sync.py`, `backend/services/tailscale.py`): Ersetzt das ungültige `asyncio.TimeoutExpired` Attribut durch `(asyncio.TimeoutError, TimeoutError)`, sodass Timeouts beim Prozess-Wait fehlerfrei abgefangen werden.
- **Sync-Meldungen & Deduplizierung** (`backend/services/sync.py`, `backend/api/routes/pages.py`): `status.messages` wird vor jedem Sync-Lauf zurückgesetzt. Verdoppelte/akkumulierte historische Log-Meldungen werden in `admin_sync` gefiltert und dedupliziert.
- **Dashboard-Matrix-Stats & Live-Anzeige** (`backend/api/routes/matrix.py`, `templates/index.html`): `GET /api/v1/matrix/stats` liefert nun explizit verschachtelte `indexer`- und `searcher`-Dictionaries zur direkten Live-Darstellung von Shard-Anzahl, Index-Größe und Queue-Länge im Haupt-Dashboard.
- **ContextManager Generator Exception-Fix** (`backend/core/storage.py`): In `_locked_write` wurde das doppelte `yield` im `except`-Block entfernt, wodurch `RuntimeError: generator didn't stop after throw()` bei Exceptions in Python 3.14+ verhindert wird.

### Dependencies
- **`aiosqlite>=0.21.0`** (neue Abhängigkeit für den asynchronen SQLite-Zugriff).


## [2.15.3] - 2026-08-02

### Security
- **XSS-/JS-Breakout-Härtung in Templates** (`templates/settings/apikeys.html`, `templates/settings/mcp.html`, `templates/settings/wikis.html`, `templates/index.html`, `templates/status.html`):
  - Inline-`onclick`-Handler mit interpolierter Benutzereingabe durch sichere Muster ersetzt: `|tojson` für JS-Kontexte (z. B. `openRevealModal({{ key.id|tojson }}, {{ key.name|tojson }})`), DOM-basiertes Auslesen bei Copy-Buttons (`document.getElementById(...).textContent`) und `data-slug`-Attributzugriff (`btn.closest("tr").getAttribute("data-slug")`) statt String-Interpolation in `settings/wikis.html`.
  - `globalMcpKey`/`newlyGenApiKey` in `settings/mcp.html` mit `|tojson` statt roher String-Interpolation in `<script>`-Block.
  - Wiki-Parameter in Fetch-URLs (`index.html`, `status.html`) mit `|urlencode` abgesichert.
  - Alle 15 `target="_blank"`-Links mit `rel="noopener noreferrer"` versehen (base.html, status.html, about.html, about_de.html, update.html, settings/update.html, settings/tailscale.html).

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Doppelte Element-ID**: `id="syncBtn"` in `templates/status.html` kollidierte mit dem Sidebar-Link in `base.html` — in `syncNowBtn` umbenannt (inkl. JS-Referenz).
- **i18n-JS-Strings**: 13 `confirm('{{ _('...') }}')`-Aufrufe auf `|tojson` umgestellt (Apostroph-Bruch-Risiko bei Übersetzungen); hardcodierter Neustart-Text in `update.html` auf Übersetzungsschlüssel `update.restart_confirm` umgestellt.
- **Barrierefreiheit**: 6 `<label>` ohne Control-Referenz durch `for`-Attribute bzw. `<fieldset>/<legend>` ersetzt (mcp.html, apikeys.html, wikis.html); Heading-Sprung h1→h3 im Reveal-Modal (`settings.html`) zu h2 korrigiert; `:focus-visible` in `tags.css` erhält sichtbaren Outline statt `outline: none`.
- **CSS**: `.search-input` und `.animate-fade-in` (inkl. `@keyframes fade-in`) in `input.css` definiert und Tailwind-Build neu kompiliert; `graph.css` auf `clamp(420px, 62dvh, 640px)` bzw. `100dvh` im Fullscreen umgestellt; 4 Inline-Styles (`ingest.html`, `editor.html`) durch Tailwind-Klassen ersetzt; `.wiki-input-mono`-Regel in `wikis.css` ergänzt.

## [2.15.2] - 2026-07-31

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Benutzerverwaltung: Löschen und Bearbeiten von Benutzern/Admins repariert und erweitert** (Settings → Users):
  - **Neue Bearbeiten-Funktion (Frontend + Backend)**: Jeder Benutzer (auch Admins) kann jetzt direkt in der Tabelle über den neuen [EDIT]-Bearbeiten-Button geöffnet und über ein Modal angepasst werden — Benutzername, Passwort, Rolle und Aktiv-Status. Backend-Route `POST /users/{user_id}/edit` in `backend/api/routes/auth.py` nutzt die bisher ungenutzte `update_user()`-Funktion aus `core/storage.py`.
  - **Schutz vor Lockout**: Selbst-Deaktivierung und Selbst-Entzug der Admin-Rolle sind blockiert; der letzte verbliebene Administrator kann weder gelöscht, deaktiviert noch degradiert werden.
  - **Robustes Löschen**: Der Lösch-Button funktioniert nun auch zuverlässig — fehlende Benutzer führen zu einer klaren Fehlermeldung statt eines stillen Fehlschlags, und Benutzer ohne gültige ID werden nicht mehr mit kaputten Formular-Aktionen (Doppel-Slash → 404) gerendert.
  - **Defensive Datenspeicherung** (`backend/core/storage.py`, `backend/api/routes/api.py`): `get_user`, `get_user_by_name`, `update_user`, `delete_user` und der API-`GET /users`-Endpunkt verwenden jetzt `.get()` statt `[]`, sodass fehlerhafte/legacy `users.json`-Einträge ohne `id`/`username` keinen 500er (KeyError) mehr auslösen.
  - **i18n** (`lang/de.json`, `lang/en.json`): Neue Übersetzungsschlüssel `users.edit`, `users.edit_title`, `users.edit_desc`, `users.save`, `users.cancel`, `users.password_placeholder`.

## [2.15.1] - 2026-07-31

### Added
- **Konfigurierbare Tailscale Proxy-Adresse (Settings → Tailscale)**: Neue Möglichkeit, die Proxy-Ziel-URL für Tailscale Serve/Funnel direkt in den Einstellungen zu ändern, mit automatischer Speicherung in `tailscale.json` und Anwendung in `serve.json`.
  - **Neues Eingabefeld „Proxy-Adresse (Ziel-URL)"** (`templates/settings/tailscale.html`): Monospace-Input mit Platzhalter, platziert zwischen Port-Konfiguration und Checkboxen. Erlaubt benutzerdefinierte Proxy-URLs (z. B. `http://127.0.0.1:44419`) statt des Standard-Fallbacks `http://127.0.0.1:<App-Port>`.
  - **Frontend-Integration** (`static/js/tailscale.js`): `populateForm()` befüllt das Feld aus der gespeicherten Konfiguration; `handleTailscaleSetup()` und `handleTailscaleSaveOnly()` senden `proxy_target` im Payload mit.
  - **Backend-API Erweiterungen** (`backend/api/routes/api.py`):
    - `GET /system/tailscale`: Liefert `proxy_target` in der Konfigurationsantwort (via `get_proxy_target()`).
    - `POST /system/tailscale`: Speichert `proxy_target` in `tailscale.json`.
    - `POST /system/tailscale/setup`: Übergibt `proxy_target` an `setup_all()` für die `serve.json`-Generierung.
  - **i18n** (`lang/de.json`, `lang/en.json`): Neue Übersetzungsschlüssel `tailscale_field_proxy_target` und `tailscale_field_proxy_target_hint` in Deutsch und Englisch.
  - **Serve-Config-Generierung** (`backend/services/tailscale.py`): `build_serve_config()` verwendet bereits `get_proxy_target()`, welches die benutzerdefinierte `proxy_target`-URL bevorzugt und nur bei leerem Wert auf `http://127.0.0.1:<app_port>` zurückfällt.

## [2.15.0] - 2026-07-31

### Added
- ** Tailscale SSL/TLS Certificate Provisioning & Web UI Integration (`tailscale cert`)**:
  - **Zertifikatsanforderung & Backend Service** (`backend/services/tailscale.py`): Neue Funktion `fetch_cert()` führt `tailscale cert <dns_name>` aus, um SSL/TLS-Zertifikate von Let's Encrypt abzurufen. Automatische Ausführung bei `apply_serve_funnel`.
  - **Admin REST API Endpunkt** (`backend/api/routes/api.py`): Neuer Endpunkt `POST /api/v1/system/tailscale/cert` zur manuellen Zertifikatsanforderung.
  - **Web UI Buttons & i18n** (`templates/settings/tailscale.html`, `static/js/tailscale.js`, `lang/de.json`, `lang/en.json`): Schnell-Button ` Abrufen` in der Live-Status-Karte sowie Aktions-Button ` SSL/TLS Zertifikat abrufen (tailscale cert)`.
  - **Dokumentations-Updates** (`templates/docs.html`, `templates/docs_de.html`, `README.md`): Erweiterte Anleitungen für Tailscale HTTPS-Zertifikate und `tailscale cert`.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Docker Container SyntaxError Crash** (`backend/api/routes/pages.py`): Behebung eines Syntax-Fehlers in Zeile 2144 (beschädigtes String-Literal), der den FastAPI Container beim Start abstürzen ließ und eine Endlos-Reboot-Schleife verursachte.
- **Docker Healthcheck & Unauthenticated Status Endpoints** (`backend/main.py`): Hinzufügen von unauthentifizierten Endpunkten (`/LLMWikiNG/status`, `/status`, `/health`), damit Docker HEALTHCHECK (`curl -f`) nicht mehr durch 401 Unauthorized fehlschlägt.
- **Docker Build Context & OOM Prevention** (`.dockerignore`, `Dockerfile`, `docker/entrypoint.sh`):
  - `.dockerignore` angelegt zum Ausschluss großer/lokaler Volume-Ordner (`ts-data`, `ts-config`, `.pytest_cache`, `.git`).
  - `CARGO_BUILD_JOBS=2` im `Dockerfile` zur Vermeidung von OOM-Kills (Code 137) während der Rust/C++ Kompilierung.
  - Bash Parameter-Expansion in `entrypoint.sh` unter `set -u` abgesichert.

## [2.14.0] - 2026-07-31

### Added
- ** Tailscale & Funnel Integration (Settings -> Tailscale)**: Same-Container Integration von Tailscale (Daemon, `serve` und `funnel`) in den LLMWikiNG-Container.
  - **Einstellungen-Tab `Tailscale`** (`templates/settings/tailscale.html`, `static/css/tailscale.css`, `static/js/tailscale.js`): Neues GUI-Modul unter Einstellungen zur One-Click Konfiguration und Verwaltung.
  - **Dauerhafte Host-Persistenz**: Alle Tailscale-Zustände (`tailscaled.state`), Keys und Serve/Funnel Konfigurationen liegen auf persistenten Host-Volumes (`ts-data`, `ts-config`, `data/tailscale.json`). Beim Ersetzen/Neuerstellen des Containers startet Tailscale sofort automatisch mit den bestehenden Zugangsdaten weiter (`auto_restore_on_startup`).
  - **Dynamische Hostname-Konfiguration**: Keine hartcodierten Keys oder Hostnames im Docker-Image/Compose. Die Einstellungen werden ausschließlich über `data/tailscale.json` bzw. den Admin-Settings-Tab definiert.
  - **Unabhängiger Daemon-Neustart-Button**: Neuer Button *„Tailscale neustarten“* (`POST /api/v1/system/tailscale/restart`), um den `tailscaled` Daemon unabhängig vom laufenden LLMWikiNG Webserver neu zu starten.
  - **Sichere Key-Verwaltung** (`backend/services/tailscale.py`, `backend/core/security.py`): Speicherung in `data/tailscale.json` (chmod 0o600) mit umkehrbarer System-Secret Verschlüsselung (`encrypt_tailscale_key`) und Passwort-Schutz bei Anzeige.
  - **Status & URL Anzeige**: Live-Anzeige von Daemon-Status, MagicDNS Hostname (`<node>.<tailnet>.ts.net`), Tailscale-IPs, HTTPS Zertifikatsstatus und kopierbarer public Funnel-URL.
  - **KI-Agenten & MCP Access Guide**: Vorkonfigurierte MCP-SSE & REST-API Snippets für Claude, Grok, Cursor und AGY.
  - **Docker & Compose Update** (`Dockerfile`, `docker-compose.yml`, `docker/entrypoint.sh`): Installation von `tailscale`, `iptables`, `iproute2` im Container-Image, Entrypoint-Start von `tailscaled` und Mounting von TUN-Device sowie Volume-Strukturen (`ts-data`, `ts-config`).
  - **Audit Logging** (`backend/services/audit.py`): Neue Audit-Kategorie `tailscale` und Protokollierung aller Konfigurations-, Setup-, Up-, Down-, Restart- und Reveal-Aktionen.
- **Remote Raw-Duplikat-Cleanup Tool** (`cleanup-raw-duplicates.py`): Standalone-Skript zur Identifikation und Batch-Löschung verbliebener Datums-Präfix Raw-Duplikate auf Remote-Servern über die REST-API.
- **Testsuite für Bugfixes & Python 3.14** (`tests/test_bugfixes_214.py`, `tests/test_sync_bugs.py`): Neue Tests für Fernet-Verschlüsselung, Sync-Typkonsistenz, mtime-Schnellchecks, Path-Traversal-Schutz, Konflikt-Erkennung und Dateisperren.
- **Sync UI & CSS Komponenten (`frontend/src/css/input.css`)**: Dedizierte CSS-Klassen `.sync-badge`, `.sync-spinner` und `.sync-banner` für konsistentes visuelles Feedback.

### Security & Crypto
- **Fernet API- & MCP-Key Verschlüsselung** (`backend/core/security.py`): Umstellung der API-, MCP- und Tailscale-Key Verschlüsselung auf Fernet (AES-128-CBC + HMAC) mit Abwärtskompatibilität für ältere `URLSafeTimedSerializer`-Tokens.
- **Path-Traversal Schutz & Pfad-Validierung** (`backend/services/wiki.py`, `backend/api/routes/pages.py`): Striktes Prüfen von Stammverzeichnis-Grenzen (`filepath.resolve().startswith(...)`) in `read_wiki_file()` und `edit_save()` zur Vermeidung von Traversal-Sicherheitslücken.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Vollständige Überarbeitung der Synchronisation & Bugfix-Paket S1–S19 (`backend/services/sync.py`, `backend/services/watcher.py`, `templates/`)**:
  - **Typkonsistenz `do_sync()` / `do_sync_async()` (S1)**: `do_sync_async()` und `do_sync()` liefern auch im `skipped`-Fall stets ein Wörterbuch `dict` zurück (behebt `TypeError: 'SyncStatus' is not subscriptable`).
  - **Async Tag-Sync (S2)**: `do_sync_async()` führt `sync_tags_for_wiki()` aus, damit automatische Tags und `data/tags.json` bei API- und Watcher-Syncs aktualisiert werden.
  - **Titel-Erkennung Regex Fix (S3)**: `#s+` Regex-Tippfehler in `sync_tags_for_wiki()` korrigiert (`r"^#\s+(.+)$"`).
  - **Watcher Typisierung & Stabilität (S4, S5, S18)**: `_pending` korrekt als `Future` typisiert, Exception-Handling für geschlossene Event-Loops ergänzt und bis zu 3 Retries mit Backoff bei Watcher-Sync-Fehlern hinzugefügt.
  - **Präzise UTC-Zeitstempel (S6, S13)**: 1h-Puffer in `set_last_sync()` entfernt und timezone-aware UTC `datetime` genutzt.
  - **System-Dateifilter (S7)**: Systemdateien (`index.md`, `log.md`, `ingestlater.md`) werden aus `pages_count` in `SyncStatus` herausgefiltert.
  - **Performance mtime-Schnellcheck (S8)**: Vorab-Prüfung (`mtime_ns` + `size`) in `is_sync_needed()` verhindert teures Hashen bei unveränderten Wikis.
  - **Verzögerte Cache-Invalidierung (S9)**: Cache-Invalidierung erfolgt erst nach erfolgreichem `qmd embed` und Index-Neuaufbau.
  - **Nicht-blockierender Hintergrund-Sync (S10)**: `request_sync_background()` führt Syncs ohne laufende Event-Loop in einem Hintergrund-Thread aus.
  - **Dataclass-Robustheit (S11, S12)**: `SyncStatus.load()` filtert unbekannte JSON-Keys; `_wiki_sync_hash_file()` vermeidet ungewolltes `mkdir()`.
  - **Interaktiver AJAX-Sync & UI (S14, S15)**: `/admin/sync` auf `status.html` nutzt AJAX mit Spinner; Startseite `index.html` prüft Sync-Bedarf dynamisch per JS.
  - **Interactive 409 Conflict Dialog in Editor (S17)**: Formular-Submit im Editor nutzt `window.savePage()` und sendet JSON an `/edit/save`, um HTTP 409 Bearbeitungskonflikte sauber abzufangen.
- **Python 3.14 Datetime Deprecation Fixes**: Ersetzen aller veralteten `datetime.now()` und `datetime.fromtimestamp()` Aufrufe durch timezone-aware `datetime.now(timezone.utc)` und `datetime.fromtimestamp(..., tz=timezone.utc)` in API-Routen, Storage-, Lint-, Backup- und Wiki-Services.
- **Thread- & Prozess-sichere Dateisperren (`backend/core/storage.py`)**: `_locked_write()` Kontext-Manager mit `fcntl.flock` schützt `data/users.json` und `data/keys.json` vor Concurrent-Write Race Conditions.
- **Bearbeitungskonflikt-Erkennung (`backend/services/editor.py`, `backend/api/routes/pages.py`)**: `detect_conflict()` vergleicht nun `client_loaded_hash` exakt gegen den `content_hash` auf der Festplatte.
- **Logbuch-Parsing mit Bindestrichen (`backend/services/wiki.py`)**: Überarbeitete Regex- und Zeilentrennung in `get_recent_logs()` erlaubt Titel und Dateinamen mit Bindestrichen.
- **Such-Tag Extraction Fix (`backend/services/search.py`)**: `parse_search_tags()` trennt `#hashtags` und `tag:foo` präzise ab, ohne Endbuchstaben abzuschneiden.
- **MCP-Server Feature-Toggle Middleware (`backend/main.py`)**: Deaktivierter `ENABLE_MCP_SERVER` schlägt `/mcp` Anfragen mit HTTP 503 fehl.


## [2.13.19] - 2026-07-30

### Added
- **Tag-System & JSON-Persistenz** (`backend/services/tags.py`, `data/tags.json`): Überarbeitung der Tag-Extraktion & Indexierung. Unterstüzung für YAML-Listen (`- tag`), String-Tags (`[a, b]`), Komma-separierte Formate und Inline-Hashtags (`#tagname`). Tag-Indizes werden dauerhaft in `data/tags.json` im `data/`-Ordner gespeichert und per Wiki isoliert gepflegt.
- **Wikipedia-Artikel-Style & Footer-Tags** (`templates/page.html`): Wiki-Seiten zeigen passende Tags nun unter dem Artikel in einer strukturierten *„Kategorien & Tags“*-Box im Wikipedia-Stil. Alle Tags sind klickbar und führen zur gefilterten Tag-Ansicht.
- **Automatische Tag-Generierung bei Ingest & Sync** (`backend/services/editor.py`, `backend/services/sync.py`): Automatische Tag-Generierung (`auto_generate_tags_for_content`) bei Ingest ohne Frontmatter-Tags. Der Sync (`sync_tags_for_wiki`) ergänzt fehlende Tags im Frontmatter unverschlagworteter Seiten und baut `data/tags.json` auf.
- **Inline-Hashtag Verlinkung** (`backend/services/markdown.py`): `#hashtags` im Markdown-Fließtext werden automatisch in klickbare Links umgewandelt (`/tags?wiki=...&tag=...`).
- **Gezielte Tag-Suche** (`backend/services/search.py`, `templates/search.html`): Volltextsuche unterstützt `tag:name` und `#name` Syntax sowie Relevanz-Bonus für Tag-Treffer und zeigt Tag-Pills in den Suchergebnissen an.
- **Interaktive Tags-Seite** (`templates/tags.html`, `backend/api/routes/pages.py`): Tags-Übersicht zeigt Tag-Cloud und gefilterte Seiten gleichzeitig zur bequemen Navigation.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Dashboard Wiki-Karten 404 Fix** (`templates/index.html`): Wiki-Karten auf der Startseite verlinken nun auf `ws.slug` anstelle des Anzeigenamens `ws.name`, um 404-Fehler beim Anklicken von Wikis mit Leerzeichen im Namen (z. B. *„Main Wiki“*) zu verhindern.
- **Pending Ingest Datei-Löschung & Duplikat-Schutz** (`backend/api/routes/api.py`, `backend/api/routes/pages.py`): Ingestierte Quelldateien aus `pending` werden nach erfolgreicher Verarbeitung (`returncode == 0`) nun bedingungslos gelöscht, statt an Datums-Präfix-Prüfungen zu scheitern. Verhindert das Aufstauen ausstehender Dateien und kaskadierende Datums-Präfixe.
- **Default-Wiki & Multi-Wiki Slugs** (`backend/api/routes/pages.py`, `templates/`): `_default_wiki()` bevorzugt nun den `main`-Slug, falls vorhanden (statt starr das erste Element in `wikis.json`). Wiki-Switcher und Formulare in allen Templates (`base.html`, `graph.html`, `ingest.html`, `search.html`, `export_list.html`) nutzen nun konsistent `w.slug` anstelle des Anzeigenamens `w.name` als Formularwert und URL-Parameter.
- **Artikel H1-Überschriften & Scrape-Bereinigung** (`backend/api/routes/pages.py`, `backend/services/wiki.py`): `_render_page` stellt sicher, dass jede Artikel-Seite eine korrekte `<h1>`-Überschrift mit dem echten Frontmatter-/H1-Titel enthält. `clean_ingest_content` filtert Blogger/WordPress-Scrape-Artefakte (Kommentar-Felder, Share-Buttons, Blog-Archiv) sauber heraus, ohne die Haupt-H1-Überschrift zu löschen.
- **Index-Seiten Überschriften-Duplikat** (`backend/services/sync.py`): Doppelter Header `## Concepts` gefolgt von `### Concept` auf `index.md` durch sauberes `## Inhaltsverzeichnis` ersetzt.

## [2.13.18] - 2026-07-29

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Health Endpoint Fix** (`backend/api/routes/api.py`): Typo bei `datetime`-Modulimport korrigiert, um HTTP 500 Fehler zu beheben.
- **Flexibles MCP Auth-Handling & Dual-Auth Fix** (`backend/main.py`): `McpApiKeyMiddleware` umstrukturiert, sodass per-User MCP-Keys, globale MCP-Keys sowie reine API-Keys flexibel ohne Doppel-Header-Zwang akzeptiert werden.
- **Web UI Session & 307 Loop Fix** (`backend/api/deps.py`, `backend/api/routes/auth.py`): Auth-Redirects nutzen nun `303 See Other` (statt `307`) und generieren dynamische Cookie-Flags (`secure=is_https`).
- **REST Endpunkte & Aliase** (`backend/api/routes/api.py`, `backend/main.py`): REST-Endpunkte `/raw`, `/export`, `/system/users`, `/system/api-keys`, `/wikis/{wiki}/page/{slug}` sowie OpenAPI-Dokumentationspfade (`/docs`, `/redoc`, `/openapi.json`) wiederhergestellt.
- **Search URL Slugs** (`backend/services/search.py`): Cross-Wiki-Suche verwendet nun Wiki-Slugs statt Anzeigenamen in URLs.
- **Raw File Ingest Isolation & Dedup** (`wiki.sh`, `backend/services/wiki.py`): Ingest bereinigt kaskadierende Datums-Präfixe (`CLEAN_BASENAME`) und speichert Raw-Dateien isoliert pro Wiki unter `raw/<wiki>/`. `get_wiki_stats` zählt Raw- und Export-Dateien getrennt pro Wiki.

## [2.13.17] - 2026-07-29

### Added
- **Tag-Chip CSS** (`static/css/tags.css`): Dediziertes Stylesheet mit `.page-tags`, `.tag-chip`, `.tag-cloud`, `.tag-cloud--large` und `.tag-chip--counted` Klassen nach Planvorgabe.
- **Conflict-Dialog im Browser** (`static/js/editor.js`): Bei HTTP 409 speichert die Seite nicht still, sondern zeigt einen confirm-Dialog (overwrite/cancel) – der Nutzer entscheidet. Plan-Anforderung 3.4.
- **Multi-Wiki in wiki.sh** (`wiki.sh`): Neues `--wiki <slug>` Flag. `WIKI_DIR` wird automatisch aus `WIKIS_ROOT`/`WIKI_SLUG` gebildet. `COLLECTION_NAME` folgt dem Schema `wiki_<slug>`. Plan-Anforderung 4.
- **Background File-Watcher** (`backend/services/watcher.py`): Überwacht Wiki-Verzeichnisse via watchdog. Startet bei `"enable_watcher": true` in `config.json`. Debounced (2s) inkrementeller Sync bei .md-Änderungen. Plan-Anforderung 5.
- **Page Versioning / History** (`backend/services/history.py`): Dateibasierte Versionierung ohne Git. `save_version()`, `list_versions()`, `get_version()`. Maximal 30 Versionen pro Seite. Vollständig in Web-Editor, REST API (`POST /wikis/{wiki}/pages`) und MCP (`okf_write_concept`) integriert. Neue Endpoints `GET /wiki/{wiki}/{slug}/history` und `GET /wiki/{wiki}/{slug}/history/{version_id}`.
- **PDF-Export** (`backend/services/export.py`): `export_pdf(wiki, slug)` erzeugt PDF via weasyprint aus dem bestehenden HTML-Export. Plan-Anforderung 8.
- **`enable_watcher` Konfiguration** (`config.json`, `backend/core/config.py`): Neuer boolean `enable_watcher` (Default: false) steuert den Background File-Watcher.
- **`qmd_embed_timeout` Konfiguration** (`config.json`, `backend/core/config.py`, `backend/services/sync.py`): Konfigurierbarer Timeout für `qmd embed` (Default: 180s).
- **Logging Refactoring** (`backend/services/sync.py`): `print()`-Aufrufe durch strukturierte `logging.getLogger("llmwiking.sync")`-Aufrufe ersetzt.
- **Sicherheits-Härtung (Security Audit 2026)**:
  - **Timing-safe Key Verification** (`backend/core/security.py`): `verify_api_key()` und `verify_mcp_key()` nutzen jetzt `hmac.compare_digest()`.
  - **Query-Param Key Restriction** (`backend/api/deps.py`, `backend/main.py`): API- und MCP-Keys werden nur noch über Request-Header akzeptiert (`X-API-Key`, `X-MCP-Key`). Query-Parameter (`?api_key=`, `?mcp_key=`) deaktiviert.
  - **Path-Traversal Schutz** (`backend/core/paths.py`): Neue safe path helpers `safe_wiki_root()` und `safe_page_path()`.
  - **GET User-Delete auf POST umgestellt** (`backend/api/routes/auth.py`, `templates/settings/users.html`).
  - **CSRF Token-Hilfsfunktionen** (`backend/core/security.py`): `create_csrf_token()` und `verify_csrf_token()`.
  - **XSS HTML-Sanitizing** (`backend/services/markdown.py`): `sanitize_html()` bereinigt gerendertes HTML/Preview vor der Ausgabe.
  - **Auth Rate-Limiting** (`backend/services/rate_limit.py`): IP-basiertes Rate-Limiting für Login-Versuche (8 Versuche pro 5 Minuten).
  - **Dateirechte & Input-Validierung**: `config.json` wird mit `chmod 0o600` gespeichert. `run_ingest_async()` prüft absolute Pfadgrenzen.
- **Docker-Log & MCP-Stabilität (Error Log Improvement Plan)**:
  - **FastMCP Lifespan Management** (`backend/main.py`): `session_manager.run()` wird im App-Lifespan ordnungsgemäß gestartet und beendet (`mcp_session_manager`), um `Task group is not initialized` bei Streamable HTTP zu beheben.
  - **Import `asyncio`** (`backend/main.py`): Ergänzt in Top-Level Imports.
  - **SSE Disconnect Handling** (`backend/main.py`): `ClosedResourceError`, `BrokenResourceError` und `ClientDisconnect` in `McpApiKeyMiddleware` abgefangen, um 500er Traceback-Spam bei abbrechenden SSE-Clients zu verhindern.
- **Erweiterung `clean_release.sh`** (`clean_release.sh`): Skript bereinigt zusätzlich `mcp_keys.json`, `audit_logs.json`, per-Wiki `sync_status/`, `.history`-Verzeichnisse sowie temporäre Test-Wikis aus qmd.
- **Remote Bug Report Fixes**:
  - **Health Endpoint Fix** (`backend/api/routes/api.py`): Typo `datetime.now()` zu `datetime.datetime.now()` behoben, um HTTP 500 zu beseitigen.
  - **Flexibleres MCP Multi-Header Auth** (`backend/main.py`): `McpApiKeyMiddleware` erlaubt den Zugriff via per-User MCP-Key, globalem MCP-Key oder reinem API-Key ohne starren Doppel-Header-Zwang.
  - **Prevent Raw File Duplication & Isolation** (`wiki.sh`, `backend/services/wiki.py`): Ingest speichert Raw-Dateien isoliert pro Wiki unter `raw/<wiki>/` und bereinigt kaskadierende Datums-Präfixe (`CLEAN_BASENAME`). `get_wiki_stats` zählt Raw- und Export-Dateien getrennt pro Wiki.

### Changed
- **wiki.sh**: VERSION auf 2.13.17 aktualisiert. `WIKI_DIR` default von `./wiki` auf `./wikis/main`.
- **tags.html**: Nutzt jetzt `tag-chip` / `tag-cloud--large` / `tag-chip--counted` CSS-Klassen aus `tags.css`.
- **requirements.txt**: `watchdog>=4.0.0` für den File-Watcher. `weasyprint>=62.0` (auskommentiert, optional) für PDF-Export.
- **SyncStatus persistent** (`backend/services/sync.py`): `SyncStatus` erweitert um `wiki`, `content_hash`, `last_success`, `last_attempt`, `error`, `pages_count`-Felder. Neue `to_dict()`, `load()`, `save()`-Methoden für per-Wiki JSON-Persistenz unter `DATA_DIR/sync_status/<wiki>.json`.
- **MCP Conflict-Detection** (`backend/api/routes/mcp.py`): `okf_write_concept` prüft bei bestehenden Seiten den `content_hash` via `detect_conflict()` – bei Abweichung wird ein CONFLICT-Fehler gemeldet, es sei denn `force=True` wird gesetzt.
- **API Health mit SyncStatus** (`backend/api/routes/api.py`): `GET /api/v1/system/health` liefert jetzt pro Wiki Sync-Daten aus `SyncStatus.load()` inklusive `timestamp`.
- **Versionsnummer überall erhöht**: `VERSION` auf `2.13.17`, CSS-Dateien (`audit.css`, `graph.css`, `wikis.css`) Version-Kommentare aktualisiert, `config.py`-Fallbacks angepasst.

## [2.13.16] - 2026-07-29

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Conflict-Detection jetzt wirksam** (`backend/services/editor.py`): `ensure_okf_frontmatter()` aktualisierte den `content_hash` bisher nicht bei bestehenden OKF-Seiten – die Detection war dadurch wirkungslos. Neue Funktion `update_content_hash(content, updated_by)` schreibt bei jedem Speichern `content_hash`, `updated` (ISO-8601 UTC) und `updated_by` (`"web"` / `"mcp"` / `"cli"`) ins Frontmatter, ohne andere Felder zu verändern.
- **Tag-Suche case-insensitiv** (`backend/api/routes/pages.py`): Tag-Vergleiche nutzen jetzt durchgehend `normalize_tag()` – `tag:Privacy` und `tag:privacy` liefern identische Ergebnisse.
- **`get_tag_cloud()` nach Häufigkeit sortiert** (`backend/services/tags.py`): War bisher alphabetisch sortiert; jetzt absteigend nach Anzahl, bei Gleichstand alphabetisch (konsistent mit `list_all_tags()`).

### Added
- **`update_content_hash()`** (`backend/services/editor.py`): Neue öffentliche Hilfsfunktion, die `content_hash`, `updated` und `updated_by` in vorhandenem Frontmatter aktualisiert. Akzeptiert `updated_by`-Parameter (`"web"` / `"mcp"` / `"cli"`).
- **`updated` und `updated_by` Felder** (`backend/services/editor.py`, `backend/api/routes/mcp.py`): Alle Schreibpfade (Web-Editor, MCP `okf_write_concept`) setzen jetzt diese Felder im Frontmatter. Plan-Anforderung 3.1.
- **`content_hash` im MCP-Schreibpfad** (`backend/api/routes/mcp.py`): `okf_write_concept` berechnet und schreibt jetzt `content_hash` ins Frontmatter – Conflict-Detection funktioniert damit auch für agent-erstellte Seiten.

### Changed
- **Tag-Filter vor qmd-Call** (`backend/api/routes/pages.py`): Tag-Kandidaten-Set wird jetzt aus dem Tag-Index gebaut *bevor* qmd aufgerufen wird. Bei leerem Kandidaten-Set (kein Treffer für Tag-Kombination) wird qmd komplett übersprungen. Messbar schneller bei engem Tag-Filter.
- **AND-Verknüpfung mehrerer inline-Tags** (`backend/api/routes/pages.py`): `tag:privacy tag:mcp` und `#privacy #mcp` werden als AND-Verknüpfung ausgewertet – nur Seiten mit allen genannten Tags erscheinen. Vorher wurde nur der erste Tag berücksichtigt.
- **`ensure_okf_frontmatter()` mit `updated_by`-Parameter** (`backend/services/editor.py`): Signatur erweitert; Default `"web"`.

## [2.13.15] - 2026-07-29

### Added
- **Ingest-Tag-Integration**: `wiki.sh` liest `$SUGGESTED_TAGS` aus der Umgebung und setzt sie im Frontmatter der erstellten Seite (statt hartcodiertem `tags: []`). Web-Ingest generiert bereits Tag-Vorschläge via `suggest_tags_from_content()`; die Pipeline war jedoch unterbrochen – die Vorschläge wurden nie an `wiki.sh` übergeben. Behoben in `wiki.sh` und MCP `okf_ingest_text`.
- **API `POST /api/v1/wikis/{wiki}/pages`**: Akzeptiert jetzt optionalen `tags`-Parameter (`list[str]`) und übergibt ihn an `ensure_okf_frontmatter()`. (`backend/api/routes/api.py`)
- **`normalize_tag()`** (`backend/services/tags.py`): Neue Funktion normalisiert Tags zu lowercase mit Bindestrichen statt Leerzeichen; entfernt Sonderzeichen (Unicode-sicher). Wird in `parse_tags_from_fm()` und `get_pages_by_tag()` genutzt.
- **`is_sync_needed()` via Fingerprint-Cache** (`backend/services/sync.py`): Nutzt primär den BLAKE2b-Fingerprint-Cache (`.sync_cache.json`) statt alle Dateiinhalte zu lesen. Fallback auf `.sync_hash` wenn kein Cache vorhanden.
- **`list_all_tags()` nach Häufigkeit sortiert** (`backend/services/tags.py`): Absteigend nach Anzahl, bei Gleichstand alphabetisch.

### Changed
- **`ensure_okf_frontmatter()`**: Neuer optionaler Parameter `tags: list[str] | None`.

## [2.13.14] - 2026-07-29

### Added
- **MCP-Tool `okf_list_tags`** (`backend/api/routes/mcp.py`): Listet Tags mit Seitenanzahl pro Wiki auf (Ausgabe als strukturierte Markdown-Tabelle). Filterbar via `?tag=`.
- **API-Endpoint `/api/v1/wikis/{wiki}/tags`** (`backend/api/routes/api.py`): Gibt alle Tags eines Wikis mit Seitenanzahl zurück. optionaler `?tag=`-Filter.
- **Syntax-Test-Suite** (`tests/test_syntax.py`): 80 parametrisierte Tests für Python (AST), CSS (tinycss2), JavaScript (acorn ES2022) und HTML (lxml+html5lib).

### Changed
- **Tailwind CSS v4.3.2 neu gebaut** (`frontend/npm run build`, 55ms).
- **Sprachdateien**: Vollständige Schlüssel-Parität zwischen `de.json`/`en.json` überprüft und sichergestellt.
- **Dokumentation**: MCP-Tool-Referenz in `about.html`, `docs.html` und deutschen Varianten von 37 auf 38 Tools aktualisiert. API-Endpoint-Tabelle in README.md und docs-Seiten um `/tags`-Eintrag ergänzt.
- **Versionsnummer**: Auf 2.13.14 erhöht (VERSION-Datei).

## [2.13.13] - 2026-07-29

### Added
- **Inkrementeller Sync mit BLAKE2b-Fingerabdrücken** (`backend/services/sync.py`): Per-Datei-Fingerprinting mit `_compute_blake2b_fingerprint()`, `_compute_file_fingerprints()`, `_get_changed_files()`. `.sync_cache.json` speichert Fingerabdrücke für jede `.md`-Datei. Tag-Cache-Invalidierung während des Syncs (`tags:{wiki}`). qmd-Timeout von 60s auf 180s erhöht (`QMD_TIMEOUT`).
- **Erweiterte Suche mit `tag:`- und `#`-Syntax** (`backend/services/search.py`, `backend/api/routes/pages.py`, `static/js/search.js`, `templates/search.html`): `parse_search_tags()` extrahiert `tag:name` und `#name` aus Suchanfragen. Tag-Autocomplete-Endpoint `/search/tags-autocomplete` mit AJAX-Dropdown und Tastaturnavigation.
- **Verbesserte Ingest-Pipeline mit Chunking** (`backend/services/wiki.py`, `backend/api/routes/pages.py`): `chunk_content()` teilt große Texte (>6000 Zeichen) an Absatzgrenzen in mehrere Seiten (`Titel – Teil 1`, `Titel – Teil 2`). `suggest_tags_from_content()` schlägt Tags basierend auf vorhandenen Tags und Keyword-Matching vor.
- **HTML-Export und Wiki-Bundle-Export** (`backend/api/routes/pages.py`, `templates/page.html`, `templates/export_list.html`): `?format=html` exportiert Seiten als standalone HTML mit eingebettetem CSS. `/wiki/{wiki}/export/bundle` exportiert das gesamte Wiki als ein HTML-Dokument.

### Changed
- **Sync-Pipeline**: Erweiterte Statusmeldungen mit detaillierten Angaben zu neuen/geänderten/gelöschten Seiten.
- **Such-Pipeline**: `parse_search_tags()` wird vor jeder Suche angewendet; inline extrahierte Tags werden als `tag_filter` gesetzt.

### i18n
- **Neue Übersetzungsschlüssel** (`lang/de.json`, `lang/en.json`): `search.syntax_hint_tag` (Hinweis zur `tag:`/`#`-Syntax).

## [2.13.12] - 2026-07-29

### Added
- **Tag-Cloud-Seite (`/tags`)** (`backend/services/tags.py`, `backend/api/routes/pages.py`, `templates/tags.html`, `lang/*.json`): Neue Tags-Service-Schicht mit `parse_tags_from_fm()`, `extract_tags()`, `build_tag_index()`, `list_all_tags()`, `get_tag_cloud()`, `get_pages_by_tag()`. Tag-Cloud-Ansicht unter `/tags` mit responsiver Tag-Größen-Skalierung, Aggregat-Statistik-Karte und gefilterter Seitenliste pro Tag. Sidebar-Link in `base.html`.
- **Tag-Chips auf Wiki-Seiten** (`templates/page.html`): Seiten-Tags aus dem YAML-Frontmatter werden oberhalb des Inhalts als klickbare Chips angezeigt. Führt zu `/tags?tag=...`.
- **Tag-Filter in der Volltextsuche** (`templates/search.html`, `backend/api/routes/pages.py`): Neues `<select>`-Dropdown filtert Suchergebnisse nach Tags. `available_tags` wird aus dem Tag-Index geladen.
- **SyncStatus-Dataclass** (`backend/services/sync.py`): Strukturierte Rückgabe für `do_sync()`/`do_sync_async()` mit Feldern `qmd`, `index`, `messages`, `skipped`, `duration_ms`, `success`, `summary`. Rückwärtskompatibel über `_status`-Schlüssel im Ergebnis-Dict.
- **System-Health-Endpoint** (`backend/api/routes/api.py`): `GET /api/v1/system/health` liefert Status (ok/degraded) pro Wiki, qmd/Git-Verfügbarkeit und Cache-Statistiken.
- **Konflikterkennung im Editor** (`backend/services/editor.py`): `_compute_content_hash()` (SHA-256, erste 16 Hex-Zeichen des Body) und `detect_conflict()` vergleichen gespeicherten mit eingehendem Hash. `content_hash` wird automatisch ins YAML-Frontmatter eingefügt.

### i18n
- **Neue Übersetzungsschlüssel** (`lang/de.json`, `lang/en.json`): `sidebar.tags`, `search.all_tags`, sowie vollständiger `tags.*`-Block (page_title, heading, subtitle, no_tags, statistics, unique_tags, tagged_pages, filtered_by, clear_filter). `sidebar.tags` ist ohne Emoji (wird im Template gesetzt).

## [2.13.11] - 2026-07-28

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`. & Improved
- **MCP Server Stabilität & Bugfixes (`backend/api/routes/mcp.py` & `backend/core/config.py`)**:
  - `okf_delete_wiki`: Verzeichnis- und Metadatenexistenz wird vor der Löschung sichergestellt (`delete_wiki` gibt nun `False` bei nicht existierenden Wikis zurück).
  - `okf_create_wiki`: Existenzprüfung greift sauber an `WIKIS_ROOT / slug`, bevor `wiki_path()` das Verzeichnis anlegt.
  - `okf_process_pending`: Ingest von ausstehenden Rohquellen auf `async def` mit non-blocking `asyncio.create_subprocess_exec` und Timeout-Handling umgestellt.
  - Streamable HTTP Endpoint Mounting in `backend/main.py` erweitert.

## [2.13.10] - 2026-07-28

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Settings-Endlos-Loop zum Update-Tab behoben** (`backend/api/routes/pages.py`): Besuchte man die Einstellungsseite, wechselte sie automatisch und immer wieder zum Update-Tab. Ursache: `data/update.log` wurde nach einem System-Update nie gelöscht. Bei jedem Aufruf von `/settings` lud der Server die alte Datei, der Countdown feuert und landete auf dem Update-Tab — ein endloser Loop. Fix: `settings_get()` löscht `update.log` sobald `reloaded=1` erkannt wird, sodass nach einmaligem Durchlauf Schluss ist.

## [2.13.9] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`. & Improved
- **Kombinierter MCP App-Endpoint (`backend/api/routes/mcp.py` & `backend/main.py`)**: `get_mcp_combined_app()` führt Streamable HTTP (`/mcp`) und SSE (`/mcp/sse`) sauber unter dem selben Router zusammen. Behebt doppelte Pfad-Präfixe und Routing-Konflikte bei Gemini CLI und anderen MCP-Clients.
- **Aktualisierung MCP Client-Konfiguration (`.agents/mcp_config.json`)**: Umstellung der MCP Server Konfiguration auf den SSE-Endpoint unter `/LLMWikiNG/mcp/sse`.

## [2.13.8] - 2026-07-27

### Added & Improved
- **Optimierte Update-Prüfung (`git ls-remote`)**: In `backend/api/routes/api.py` und `backend/api/routes/pages.py` wird vorab per `git ls-remote` (read-only) geprüft, ob remote neue Commits vorliegen, bevor `git fetch` ausgeführt wird.
- **GitHub Token Support in WebUI**: Eingabefeld für GitHub Personal Access Token in `templates/update.html` und `templates/settings/update.html` hinzugefügt (für private Repositories oder Git API Ratenlimits).
- **Automatischer Server-Neustart-Countdown**: WebUI zeigt nach dem System-Update einen 5-Sekunden-Countdown für den automatischen Reconnect.
- **Erweiterte Datensicherung in `update.sh`**: `wiki/` und `wiki.sh` werden beim automatischen Backup vor Updates mit gesichert.

## [2.13.7] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **MCP Middleware Pfad-Matching (`backend/main.py`)**: `McpApiKeyMiddleware` prüft den Pfad nun flexibel (`/mcp/` oder `.endswith("/mcp")`), sodass Direct HTTP Anfragen (ohne trailing slash) korrekt authentifiziert und verarbeitet werden.
- **Git Commit Hash in MCP Update Tool (`backend/api/routes/mcp.py`)**: `okf_check_update` ruft nun sowohl den lokalen als auch den Remote-Git-Commit-Hash (`git rev-parse`) ab und gibt diese im Statusbericht aus.
- **Python 3.14 Deprecation Fix (`backend/api/routes/mcp.py`)**: Umstellung von `asyncio.iscoroutinefunction` auf `inspect.iscoroutinefunction`.
- **Ressourcenbereinigung im Audit-Service (`backend/services/audit.py`)**: Verbindungs-Schließen bei Datenbankabfragen mit `try...finally` abgesichert.

## [2.13.6] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Dual MCP Mount (Streamable HTTP & SSE) in `backend/main.py`**: MCP-Server stellt nun gleichzeitig Streamable HTTP unter `/LLMWikiNG/mcp` und SSE unter `/LLMWikiNG/mcp/sse` zur Verfügung. Behebt den Fehler `session not found` bei MCP-Clients (z.B. Gemini Plugin in `~/.gemini/config/plugins`), die den Streamable HTTP Transport nutzen.
- **MCP-Dokumentation & Vorlagen**: Dokumentation (`README.md`, `templates/docs.html`, `templates/docs_de.html`, `wikis/main/mcp-server-integration.md`) aktualisiert, um beide MCP-Transportwege (Streamable HTTP & SSE) zu dokumentieren.

## [2.13.4] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **MCP Initialization `Method Not Allowed` Fix (`backend/api/routes/mcp.py`, `backend/main.py`)**: `get_mcp_http_app()` hinzugefügt und Mounting unter `/LLMWikiNG/mcp` auf FastMCP `streamable_http_app` / `sse_app` erweitert. Behebt den Fehler `calling "initialize": sending "initialize": Method Not Allowed` beim Initialisieren der MCP-Verbindung in Antigravity (`agy`) CLI.

### Added
- **37 OpenCode Slash Commands** (`.opencode/command/*.md`): Alle 37 MCP-Prompts des LLMWikiNG-Servers als native OpenCode `/`-Autocomplete-Commands. Erstellt aus den MCP-Prompt-Definitionen des Remote-Servers, ermöglicht direkten Aufruf aller Wiki-Operationen via Slash-Befehl in OpenCode.
- **Antigravity CLI (agy) MCP-Konfiguration** (`~/.gemini/config/mcp_config.json`, `.agents/mcp_config.json`): Globale und Workspace-MCP-Konfiguration für die `agy` CLI und Antigravity IDE. Verbindet über SSE mit dem LLMWikiNG MCP-Server inkl. MCP-Key und API-Key.
- **Remote-Update-Skript** (`update_remote_mcp.py`): Python-Skript zum Aktualisieren des Remote-Servers über MCP-Client-Protokoll (SSE + `ClientSession`), aufrufbar mit API-Key als CLI-Argument.

### Documentation
- **README.md um Slash Commands Sektion erweitert**: Neuer Abschnitt " OpenCode Slash Commands" mit Kopieranleitung für alle 37 Befehle. MCP-Prompts-Tabelle mit korrekten Client-Informationen aktualisiert.


## [2.13.3] - 2026-07-27

### Added & Improved
- **Sammellöschung aller API-Keys & MCP-Keys** (`templates/settings/apikeys.html`, `backend/api/routes/auth.py`, `backend/core/storage.py`): In den Einstellungen unter *API-Keys & MCP-Keys* stehen zwei neue Buttons **"[DEL] Alle API-Keys löschen"** und **"[DEL] Alle MCP-Schlüssel löschen"** zur Verfügung, die nach Bestätigung mit dem Admin-Passwort alle bisherigen Schlüssel mit einem Klick entfernen.
- **Fehlerbehebungs-Dokumentation** (`templates/docs.html`, `README.md`): Ausführlicher Abschnitt zur Selbstdokumentation und Behebung von Entschlüsselungsfehlern (*"Entschlüsselung fehlgeschlagen"*) hinzugefügt.

## [2.13.2] - 2026-07-27

### Security & Persistenz
- **Ausschließliche System-Secret Persistenz in `config.json`** (`backend/core/security.py`): Der kryptografische `secret_key` wird beim Erstellen des ersten Administrators in `config.json` gesichert und von dort exklusiv geladen. Bei Container-Neubauten bleiben alle API- & MCP-Keys uneingeschränkt entschlüsselbar.
- **Deaktivierte Ablaufzeit beim Entschlüsseln** (`backend/core/security.py`): `decrypt_api_key` und `decrypt_mcp_key` nutzen `max_age=None`, sodass Schlüssel beim Anzeigen im WebUI-Adminbereich nicht zeitlich ablaufen.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`. & Improved
- **Passwort-Entschlüsselung in Einstellungen → MCP** (`templates/settings/mcp.html`): Eingabetaste (Enter) für die Passwort-Entschlüsselung aktiviert, Backend-Fehlermeldungen werden gerendert und gefixtes Snippet-Rendering.
- **HTML-Attribut-Escaping** (`templates/settings/wikis.html`): `escAttr`-Funktion korrigiert, um Syntaxfehler bei Single-Quotes in Inline-HTML-Events zu unterbinden.

## [2.13.1] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Jinja2 TemplateSyntaxError in Update-Tab** (`templates/settings/update.html`): Fehlenden `{% if update_available %}` Tag korrigiert.
- **JavaScript-Syntaxfehler in MCP-Tab** (`templates/settings/mcp.html`): Tippfehler im opening script tag (`<script>t>`) behoben.
- **MCP Client-Konfigurationsbeispiele** (`templates/settings/mcp.html`): Rendering-Initialisierung gefixt, damit Client-Snippets (AGY, OpenCode, Hermes) auch ohne angelegte Nutzer unbedingt geladen werden.
- **Fehlendes Error-Template** (`templates/error.html`): Template `error.html` für `render(request, "error.html", ...)` hinzugefügt.
- **Bereinigungsskript** (`clean_release.sh`): Ausnahme für `wikis/main/mcp-server-integration.md` hinzugefügt, um die MCP-Dokumentationsseite beim Release-Cleaner nicht zu löschen.

## [2.13.0] - 2026-07-27

### Added
- **Vollständige MCP-Prompts (37 Slash-Commands)** (`backend/api/routes/mcp.py`): Jedes der 37 MCP-Tools verfügt nun über einen entsprechenden `@mcp_server.prompt` Slash-Command (`/update`, `/update-lwk`, `/updatelwk`, `/ingest`, `/backup`, `/search`, `/status`, `/lint`, `/read`, `/sync`, `/wikis`, `/pages`, `/write`, `/users`, `/api-keys`, `/backups`, etc.) für AGY, OpenCode, Cursor und Claude Code.
- **MCP SSE Configuration Fix**: Standard-Header (`headers` statt `env`) in MCP-Clients für SSE-Verbindungen (u.a. `llmwiking-okf`) korrigiert.
- **MCP Tool Explorer** (`templates/settings/mcp.html`): Neue WebUI-Komponente unter Einstellungen → MCP zeigt alle 37 Slash-Commands in 9 Kategorien sowie ein kollabierbares Akkordeon aller 37 Tools.
- **Streaming Update Tool** (`okf_run_update_stream` in `mcp.py`): Neue Generator-basierte Tool-Variante mit Live-Log-Ausgabe während lang laufender Systemupdates.
- **Container-Rebuild-Warnung in WebUI** (`templates/settings/update.html`, `de.json`, `en.json`): Hinweis-Banner informiert den Benutzer, dass bei geänderten Abhängigkeiten ein Container-Rebuild erforderlich sein kann.

### Changed
- **Modul-Docstring & Referenz** (`backend/api/routes/mcp.py`, `README.md`, `templates/about.html`): Vollständige Aktualisierung aller Tool- und Prompt-Dokumentationen sowie Client-Konfigurationsbeispiele.
- **Bugfix Indentation** (`backend/services/sync.py`): IndentationError in Zeile 83 korrigiert.

## [2.12.43] - 2026-07-27

### Changed
- **Kommentare aufgeräumt**: Redundante Kommentare, Abschnittstrennzeichen und unkommentierter Code in allen Projektdateien entfernt (Python, Shell-Skripte, Dockerfile, Templates). Funktions-Dokumentation und nicht-offensichtliche Erklärungen wurden beibehalten.

## [2.12.42] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Update-Endlosschleife in WebUI** (`backend/api/routes/pages.py`): Wenn der Benutzer auf „Update ausfuehren" klickte, zeigte die WebUI nach dem Update den Log mit einem 5-Sekunden-Countdown, der automatisch auf `?tab=update&reloaded=1` weiterleitete. Beim Neuladen las `settings_get()` jedoch immer noch `data/update.log`, wodurch erneut der Log mit Countdown angezeigt wurde — eine endlose Refresh-Schleife. Fix: `settings_get()` laedt `update.log` nicht mehr, wenn `reloaded=1` im Query-String vorhanden ist.

## [2.12.41] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **`UnboundLocalError: MCP_TOOL_GROUPS` in `settings_post`** (`backend/api/routes/pages.py`): Der `generate_mcp_keys`-Branch enthielt einen lokalen Import `from core.config import save_app_config, MCP_TOOL_GROUPS`, der Python veranlasste, `MCP_TOOL_GROUPS` als lokale Variable für die gesamte Funktion `settings_post` zu behandeln. Bei allen anderen Settings-Branches (z.B. SMTP-Save) war die Variable bei Erreichen der Zeile 1578 (`mcp_tool_groups=MCP_TOOL_GROUPS`) nie zugewiesen — resultierend in `UnboundLocalError`. Der lokale Import wurde entfernt; `MCP_TOOL_GROUPS` ist bereits auf Modulebene (Zeile 38) importiert.

## [2.12.40] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **ASGI Double-Response RuntimeError bei MCP SSE-Streaming** (`backend/main.py`): Wenn waehrend eines laufenden MCP-SSE-Streams ein Fehler auftrat, versuchte Starlettes `ServerErrorMiddleware` eine zweite HTTP-Antwort zu senden, obwohl der SSE-Stream bereits `http.response.start` gesendet hatte. Dies fuehrte zu `RuntimeError: Expected ASGI message 'http.response.body', but got 'http.response.start'` (4x im Errorlog bei MCP-Tool-Aufrufen). Neue `_ResponseGuardMiddleware` auf ASGI-Ebene, die das `send`-Callable wrapt und ein zweites `http.response.start` unterdrueckt. Zusätzlich liefert `server_error_handler` fuer MCP-Pfade eine JSON-Antwort statt HTML, um den ASGI-Workflow sauberer zu handhaben.

## [2.12.39] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **MCP-Tool-Berechtigungsprüfung (`_check_tool_permission`) ignorierte `__all__`** (`backend/api/routes/mcp.py`): Der Per-User-MCP-Key lieferte `allowed_tools: ["__all__"]`, aber die Prüfung verglich nur exakte Tool-Namen (`if tool_name in allowed`). `__all__` wird jetzt explizit als „alle Tools erlaubt" interpretiert. Zusätzlich werden Tool-Gruppen (z.B. `wiki`, `pages`, `mcp`) über `MCP_TOOL_GROUPS` aus `config.py` aufgelöst.
- **Click-to-expand in Audit-Tabelle zeigte keine Details** (`static/js/audit.js`): Die Spaltennummern für das Ausklappen waren falsch (5 statt 6 nach Einfügen der Kategorie-Spalte). Korrigiert zu Spalte 6.
- **Pruning-Jahr im Audit-Config war fest auf 2025** (`templates/audit.html`): Das Pruning-Input-Feld zeigte hardcoded `2025`. Wird jetzt dynamisch aus dem aktuellen Jahr generiert.
- **CSS-Spezifitäts-Bug in Audit-Badges** (`static/css/audit.css`): Einige Badge-Styles hatten höhere Spezifität als nötig und überschrieben sich gegenseitig. Auf `!important`-freie, konsistente Selektoren umgestellt.
- **MCP-Action-Labels in Audit-Tabelle waren nicht übersetzt** (`templates/audit.html`): MCP-bezogene Aktionen (z.B. `mcp_call_tool`) wurden roh statt übersetzt angezeigt. `action_group_mcp` Key in `lang/de.json` und `lang/en.json` ergänzt.

### Changed
- **Audit-Log-Service komplett überarbeitet** (`backend/services/audit.py`): `_db_initialized`-Cache verhindert wiederholte DB-Initialisierung. Neue Funktionen `get_all_logs()` (unbegrenzter Export) und `get_total_count()` für performante Gesamtanzahl.
- **Audit-REST-API erweitert** (`backend/api/routes/api.py`): `GET /system/audit` liefert jetzt zusätzlich `category_stats` (Aufschlüsselung nach Kategorien) und `total_all`.
- **Audit-Export ohne Limit** (`backend/api/routes/pages.py`): CSV-Export nutzt jetzt `get_all_logs()` statt `limit=10000`. Saubere CSV-Generierung mit Escape-Funktion.
- **18 fehlende Aktionen im Audit-Filter** (`templates/audit.html`): MCP- und System-Aktionen wurden im Filter nicht angezeigt. Filterliste vollständig ergänzt.
- **Audit-CSS mit 12+ neuen Badge-Styles** (`static/css/audit.css`): Neue Badge-Styles für MCP-Aktionen, System-Aktionen und Erweiterte-Optionen. `ring-hover` CSS für bessere Interaktivität.

### Testing
- **63 Audit-Tests (+35 neue)** (`tests/test_audit.py`): Tests für `get_all_logs()`, `get_total_count()`, CSV-Export, DB-Initialisierung-Cache, Kategorie-Statistik.
- **`conftest.py` angepasst**: `_db_initialized` Reset via Monkeypatch für saubere Test-Isolation.
- **Alle 480 Tests bestanden.**

## [2.12.38] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **`update.log` nicht persistent in Docker** (`backend/api/routes/pages.py`): Die Datei `update.log` wurde im Projekt-Stammverzeichnis (`PROJECT_ROOT`) gespeichert, das in Docker nicht als Volume gemountet ist. Beim Container-Neustart nach einem Update ging das Log verloren. Pfad auf `data/update.log` (`DATA_DIR`) geändert, das als Docker-Volume persistiert. `update.sh` sichert `data/` bereits automatisch beim Backup.

## [2.12.37] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **`update_mcp_key` nicht importiert in `auth.py` (NameError)** (`backend/api/routes/auth.py`): Der Import von `update_mcp_key` fehlte in `auth.py`, obwohl die Funktion in der Route `POST /mcp-keys/{key_id}/edit` aufgerufen wurde. Das Bearbeiten von MCP-Keys über die Web-UI führte zu einem `NameError`. Import ergänzt.
- **`delete_mcp_key()` gab `None` zurück statt `bool`** (`backend/core/storage.py`): Die Funktion gab implizit `None` zurück, sodass die Erfolgsprüfung in `mcp.py:1422` (`if success:`) immer `False` ergab. MCP-Tools zeigten bei jedem Löschversuch „konnte nicht gefunden werden", obwohl der Key erfolgreich gelöscht wurde. `delete_mcp_key()` gibt jetzt `True` bei Erfolg zurück.
- **`system_secret_regenerate` aktualisierte `_key_cipher_mcp` nicht** (`backend/api/routes/auth.py`): Bei der Neugenerierung des System-Secrets wurden `_signer` und `_key_cipher` aktualisiert, aber nicht `_key_cipher_mcp`. Danach waren alle MCP-Keys unentschlüsselbar. `_key_cipher_mcp` wird jetzt ebenfalls mit dem neuen Secret neu instanziiert. Hinweismeldung erweitert (erwähnt MCP-Keys).
- **`@_require_tool`-Dekorator umging Tool-Berechtigungsprüfung (Sicherheitslücke)** (`backend/api/routes/mcp.py`, 37 Stellen): Die Dekorator-Reihenfolge war `@_require_tool` außerhalb von `@mcp_server.tool()`. Da FastMCP die Originalfunktion registrierte, wurde der Permission-Wrapper beim Tool-Aufruf umgangen — alle MCP-Tools waren unabhängig von den Berechtigungen aufrufbar. Korrigierte Reihenfolge: `@mcp_server.tool()` außen, `@_require_tool` innen.
- **`_default_wiki()` gab Wiki-Namen statt Slug zurück** (`backend/api/routes/pages.py`): `wikis[0]["name"]` wurde zurückgegeben, aber viele Funktionen erwarten einen Slug. Bei Wiki-Namen mit Leerzeichen oder Umlauten traten Fehler auf. Korrigiert zu `wikis[0]["slug"]`.
- **`generate_mcp_keys`-Action nutzte noch das alte globale Key-System** (`backend/api/routes/pages.py`): Die Settings-Action speicherte einen generischen MCP-Key in `config.json` statt das neue per-User MCP-Key-System zu nutzen. Bei jedem Update (git reset) ging der Key verloren. Nutzt jetzt `create_mcp_key()` aus `core.storage`.

### Changed
- **MCP-Middleware-Imports auf Modulebene verschoben** (`backend/main.py`): Alle Imports in `McpApiKeyMiddleware.__call__()` (hashlib, parse_qs, storage-Funktionen, ContextVar) wurden in `__init__()` verschoben und als Instanzattribute gespeichert. Vermeidet wiederholte Import-Overheads bei jedem Request.

## [2.12.35] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Behebung des NameErrors `update_available_flag` in `backend/api/routes/pages.py`**:
  - Wiederherstellung der Variablen-Definition `update_available_flag = (PROJECT_ROOT / "update.sh").exists()` in der Route `settings_get`.

## [2.12.34] - 2026-07-27

### Added
- **Persistentes Speichern & Leeren des Update-Logs (`update.log`)**:
  - Das Update-Log wird nun vor jedem Update geleert und das Gesamtergebnis dauerhaft in die Datei `update.log` im Projekt-Stammverzeichnis geschrieben.
  - Das Log kann so jederzeit auf der Festplatte eingesehen und beim Aufruf von *Settings -> Update* persistent angezeigt werden.

## [2.12.33] - 2026-07-27

### Added
- **Automatischer Server-Neustart nach WebUI-Update** (`backend/api/routes/pages.py`, `templates/settings/update.html`):
  - Nach der Ausführung von `run_update` wird der Server-Neustart (`_trigger_server_restart()`) automatisch im Hintergrund angestoßen.
  - Das WebUI-Update-Log zeigt ein visuelles Feedback inkl. 5-Sekunden-Countdown, woraufhin die Browserseite automatisch neu lädt.

## [2.12.32] - 2026-07-27

### Added
- **Verbesserungen der System Secret-Karte (`templates/settings/apikeys.html`)**:
  - Eingabe per **Enter-Taste** im Passwortfeld (`secretPassword`) löst nun direkt das Entschlüsseln (`revealSystemSecret()`) aus.
  - Dynamisches Sperren/Entsperren der Buttons *Anzeigen* und *Neu generieren* (`toggleSecretButtons()`) in Abhängigkeit davon, ob ein Passwort eingegeben wurde.

## [2.12.31] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Behebung der JS-Fehler bei Edit/Delete in *Settings -> Keys (MCP Keys)*** (`templates/settings/apikeys.html`):
  - Umstellung des `openMcpKeyEditModal`-Aufrufs auf sauberes Data-Attribut-Handling (`data-key-id`, `data-allowed-tools`) und Nutzung des Jinja2 `| safe`-Filters für `mcp_tool_groups`, um Syntax-Fehler im Inline-JavaScript zu verhindern.

## [2.12.30] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Behebung der JSONResponse-Importfehlers in `backend/main.py`**:
  - `JSONResponse` aus `starlette.responses` importiert, um den NameError beim Zurückweisen ungültiger MCP-/API-Keys in der Middleware zu beheben.

## [2.12.29] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Behebung der ASGI Double-Response-Fehler (`backend/main.py`)**:
  - Aufruf von `await response(scope, receive, send)` in `McpApiKeyMiddleware` auf sauberes Handhandling umgestellt, damit Starlette/FastAPI im Fehlerfall (z. B. ungültiger MCP/API-Key) keine doppelten ASGI-Antworten (`RuntimeError: Expected ASGI message 'http.response.body', but got 'http.response.start'`) erzeugt.

## [2.12.28] - 2026-07-27

### Added
- **Vollständige Entschlüsselung & Kopier-Buttons in *Settings -> MCP*** (`templates/settings/mcp.html`, `lang/de.json`, `lang/en.json`):
  - Passwort-Entschlüsselungs-Box zur Freischaltung unvollständig/abgeschnittener MCP- & API-Schlüssel in den Client-Konfigurationsbeispielen hinzugefügt (`unlockFullConfigKeys()`).
  - Eigene Kopieren-Buttons (`copySnippetCode()`) zu jedem einzelnen Konfigurations-Snippet (Antigravity CLI/IDE, OpenCode, Hermes Agent) hinzugefügt.
  - Vollständige Internationalisierung (i18n) aller Labels und Hinweistexte der MCP Client-Beispiele.

## [2.12.27] - 2026-07-27

### Added
- **Sprachdateien-Update (`lang/de.json`, `lang/en.json`, `templates/settings/apikeys.html`)**:
  - Neue Übersetzungsschlüssel für das Bearbeiten von MCP-Keys (`mcpkeys.edit`, `mcpkeys.edit_title`, `mcpkeys.edit_desc`, `mcpkeys.save`, `mcpkeys.cancel`) hinzugefügt.
  - Template `templates/settings/apikeys.html` durchgehend auf `_('mcpkeys.*')`-Übersetzungsfunktionen umgestellt.

## [2.12.26] - 2026-07-27

### Documentation
- **Dokumentations-Update (`README.md`, `templates/docs.html`, `templates/about.html`, `templates/about_de.html`)**:
  - Aktualisierung der Feature-Übersichten, API-Tabellen und Einstellungsbeschreibungen für Audit-Log Export (JSON/CSV), Server-Backups (`.tar.xz`), Per-User MCP-Keys Bearbeitung und den interaktiven MCP Client Konfigurator.

## [2.12.25] - 2026-07-27

### Added
- **Bearbeiten von Per-User MCP-Keys (`templates/settings/apikeys.html`, `backend/api/routes/auth.py`, `backend/api/routes/api.py`)**:
  - Modal-Dialog in *Settings -> Keys (MCP-Keys)* hinzugefügt, mit dem Name, zugewiesener Benutzer, Aktiv-Status und Tool-Berechtigungen (Tool-Gruppen) bestehender MCP-Keys editiert werden können.
  - Web-Route `POST /mcp-keys/{key_id}/edit` & REST-API-Endpunkt `PUT /api/v1/mcp-keys/{key_id}` implementiert.
  - Unit-Tests in `tests/test_mcp_keys.py` erweitert.

## [2.12.24] - 2026-07-27

### Added
- **Interaktiver Client-Konfigurator (`templates/settings/mcp.html`)**: Dynamische Dropdowns (1. Benutzer, 2. MCP-Schlüssel, 3. API-Schlüssel) in *Settings -> MCP* zur Erzeugung maßgeschneiderter Konfigurationsbeispiele für Antigravity CLI/IDE, OpenCode und Hermes Agent.
- **Vollständige Registrierung aller MCP-Tools (`backend/core/config.py`, `backend/api/routes/mcp.py`)**: Einbindung aller 37 MCP-Tools inklusive `okf_list_mcp_keys`, `okf_create_mcp_key` und `okf_delete_mcp_key` in `MCP_TOOL_GROUPS`.

## [2.12.23] - 2026-07-27

### Added
- **Audit-Log Export (`backend/api/routes/pages.py`, `backend/services/audit.py`)**: Neue Web- & API-Exportfunktion für Audit-Logs in JSON- und CSV-Formaten über den Endpunkt `/audit/export`.
- **Zusätzliche Audit-Kategorien & Badges (`backend/services/audit.py`, `templates/audit.html`, `static/css/audit.css`)**: Registrierung neuer Aktions-Typen (`mcp_key_create`, `mcp_key_delete`, `mcp_key_reveal`, `mcp_create_backup`, `mcp_restore_backup`, `audit_export`) mit dedizierten Farb-Badges im Frontend.

### Improved
- **CSS & UI Modernisierung (`static/css/*.css`)**: Anpassung und Verfeinerung aller CSS-Stylesheets (`audit.css`, `graph.css`, `wikis.css`, `tailwind-build.css`) mit flüssigen Animationen, verbesserten Hover-Zuständen und OKLCH-Farbschemata.

## [2.12.22] - 2026-07-27

### Added
- **Server-Backup-Verwaltung in WebUI (`templates/settings/backup.html`, `backend/api/routes/pages.py`)**: Erstellung, Auflistung, Download, Wiederherstellung und Löschung von Server-Backups direkt im Web-Interface in einer übersichtlichen Tabelle.
- **REST API für Server-Backups (`backend/api/routes/api.py`)**: Neue Endpunkte `GET /api/v1/system/backups`, `POST /api/v1/system/backups`, `POST /api/v1/system/backups/{filename}/restore` und `DELETE /api/v1/system/backups/{filename}` für automatisierte Backup-Workflows.
- **Neue MCP-Tools für Backups (`backend/api/routes/mcp.py`)**: `okf_list_backups`, `okf_create_backup` und `okf_restore_backup` hinzugefügt.
- **Lokale Sprachdateien ergänzt (`lang/de.json`, `lang/en.json`)**: Übersetzungsschlüssel für Backup-Erstellung, Backup-Tabelle, Bestätigungs-Dialoge und Aktionen hinzugefügt.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Sicheres Wiederherstellen von Backups (`backend/services/backup.py`)**: Der Entpackungsvorgang verwendet nun isolierte `tempfile.TemporaryDirectory()` Verzeichnisse außerhalb des `data/`-Ordners, um `FileNotFoundError` und versehentliche Überschreibungen während des Iterierens zu verhindern.

## [2.12.21] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Doppelte ASGI-Response in `McpApiKeyMiddleware` behoben (`backend/main.py`)**: Wenn ein unvollständiger oder ungültiger MCP- bzw. API-Key an `/mcp/`-Endpunkte gesendet wurde, wurde zwar ein 401/503 `StarletteJSON`-Response über den ASGI `send`-Channel gesendet, danach führte die Middleware jedoch fälschlicherweise `await self.app(scope, receive, send)` weiter aus. Dies führte bei Uvicorn zum Absturz mit `RuntimeError: Expected ASGI message 'http.response.body', but got 'http.response.start'`. Ein explizites `return` nach dem Aufruf von `self.app(...)` behebt das Problem vollständig.

## [2.12.20] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Registrierungs-Hinweis in Settings → Users wird nun korrekt angezeigt** (`templates/settings/users.html`, `lang/de.json`, `lang/en.json`): Der Übersetzungsschlüssel `users.registration_section_hint` fehlte in beiden Sprachdateien, sodass der rohe Key-Name als Text dargestellt wurde. Schlüssel ergänzt.
- **Registrierungs-Link auf der Login-Seite** (`templates/login.html`, `backend/api/routes/auth.py`): Die Login-Seite zeigt jetzt – wenn die Registrierung in den Einstellungen erlaubt ist – einen „Noch kein Konto? Hier registrieren"-Link an. Bei deaktivierter Registrierung wird der Link ausgeblendet. Dafür wird `registration_enabled` nun korrekt vom Login-Handler an das Template übergeben.
- **Fehlende Sprachschlüssel ergänzt** (`lang/de.json`, `lang/en.json`): `login.no_account`, `login.register_here` und `users.registration_section_hint` hinzugefügt.
- **Irreführende `default=`-Parameter in Templates entfernt** (`templates/settings/users.html`, `templates/users.html`): Die `_('key', default='...')`-Aufrufe funktionieren nicht als Key-Fallback (der Translator gibt bei fehlendem Key den Key-String selbst zurück). Alle `default=`-Parameter aus Template-Aufrufen entfernt, da die entsprechenden Keys inzwischen in den Sprachdateien vorhanden sind.

## [2.12.19] - 2026-07-27

### Added
- **Registrierungs-Toggle in Settings → Users**: Der neue Abschnitt „Sicherheit" erlaubt Administratoren, die öffentliche Benutzerregistrierung per Checkbox zu aktivieren oder zu deaktivieren. Nach dem Anlegen des ersten Admin-Kontos wird die Registrierung automatisch deaktiviert und in der `config.json` persistiert (`settings/smtp.html`, `settings/users.html`, `backend/api/routes/pages.py`, `backend/api/routes/auth.py`).

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Doppelte Emojis in Settings behoben** (`templates/settings.html`, `templates/settings/theme.html`, `templates/settings/update.html`): Entfernung redundanter Emoji-Präfixe in Settings-Headings, Theme-Buttons und Update-Bereichen, wo sowohl das Template als auch der Übersetzungsschlüssel Emojis enthielten (z. B. [CFG] [CFG] Einstellungen, [LIGHT] [LIGHT] Hell,   Dunkel, [OK] [SEC] Bleibt erhalten, [WARN] [OK] Wird ersetzt).

## [2.12.18] - 2026-07-27

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **UploadFile-Validierung beim Ingest gefixt (#1)** (`backend/api/routes/pages.py`): Beim Datei-Upload über die HTML-Route `/ingest` liefert Starlette's `request.form()` Instanzen von `starlette.datastructures.UploadFile` anstelle von `fastapi.UploadFile`. Die Typvalidierung wurde aktualisiert, sodass beide `UploadFile`-Klassen akzeptiert werden.

## [2.12.17] - 2026-07-21

### Changed
- **CSS-Dateien verbessert**: Überarbeitung und Optimierung der CSS-Stylesheets für den Wissensgraphen ([static/css/graph.css](file:///home/user/Dokumente/GitHub/LLMWikiNG/static/css/graph.css)), das Audit-Logbuch ([static/css/audit.css](file:///home/user/Dokumente/GitHub/LLMWikiNG/static/css/audit.css)) und die Wiki-Verwaltung ([static/css/wikis.css](file:///home/user/Dokumente/GitHub/LLMWikiNG/static/css/wikis.css)) mit geschmeidigen CSS-Transitions, Premium-Glassmorphism und Micro-Animations auf Buttons.

## [2.12.16] - 2026-07-21

### Changed
- **Tailwind CSS rekompiliert**: Die minimierte Tailwind-Builddatei ([static/css/tailwind-build.css](file:///home/user/Dokumente/GitHub/LLMWikiNG/static/css/tailwind-build.css)) wurde mit dem CSS-Compiler auf den neuesten Stand gebracht.

## [2.12.15] - 2026-07-21

### Added
- **Tag-basierte Kanten im Wissensgraph**: Seiten mit gemeinsamen Tags werden nun im Wissensgraph automatisch über dünne, gestrichelte blaue Kanten miteinander verknüpft, falls keine direkte Markdown-Verlinkung besteht ([backend/services/graph.py](file:///home/user/Dokumente/GitHub/LLMWikiNG/backend/services/graph.py)).
- **Verbessertes okf_create_wiki**: Das MCP-Tool aktualisiert nun automatisch die Metadaten (Name und Beschreibung) eines Wikis, falls der angegebene Slug bereits existiert, anstatt mit einer Fehlermeldung abzubrechen.
- **Typ-Filter & Pagination für okf_list_pages**: Das MCP-Tool unterstützt nun das Filtern nach Typ (Parameter `type_filter`) sowie Pagination (Parameter `limit` und `offset`).

## [2.12.14] - 2026-07-21

### Added
- **Erweiterter Linter & Cross-Linking Vorschläge**: Der Wiki-Linter ([backend/services/lint.py](file:///home/user/Dokumente/GitHub/LLMWikiNG/backend/services/lint.py)) prüft nun auch auf Seiten ohne Tags, zu kurze Seiten (< 100 Wörter) und generiert intelligente Vorschläge für Querverlinkungen verwaister Seiten. Die Ergebnisse werden im [Web-Dashboard](file:///home/user/Dokumente/GitHub/LLMWikiNG/templates/lint.html) und über das MCP-Tool `okf_lint` schön formatiert als Markdown ausgegeben.
- **Paginierung für Audit-Logs (MCP)**: Das MCP-Tool `okf_audit_logs` unterstützt nun den Parameter `offset` für Pagination bei großen Wikis.
- **Ähnlichkeitssuche bei nicht gefundenen Seiten**: Das MCP-Tool `okf_read_concept` schlägt bei nicht gefundenen Seiten-Slugs automatisch ähnliche existierende Seiten vor.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **PROJECT_ROOT in Ingest-Tools behoben**: Behebung des Fehlers `PROJECT_ROOT: unbound variable` beim Aufruf von `okf_ingest_text` und `okf_process_pending` durch Übergabe von `PROJECT_ROOT` an die Environment-Map des Subprozess-Aufrufs in `mcp.py`.

## [2.12.13] - 2026-07-21

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.

- **Chrome SIGILL Renderer-Absturz behoben (highlighter.js)** in [static/js/highlighter.js](file:///home/user/Dokumente/GitHub/LLMWikiNG/static/js/highlighter.js): Behebung eines Absturzes des Chrome-Renderer-Prozesses (Fehlercode: `SIGILL`). Dieser trat durch inkompatible JIT-Kompilierung von variablen Lookbehind-Assertions (im CSS-Value-Regex) und komplexen Verkettungen im `MutationObserver` auf. Gefixt durch Ersetzen des Lookbehinds durch ein Standard-Präfix-Pattern mit manuellem Offset-Skipping im Match-Loop, sowie Vereinfachung des Element-Checks im Observer.

## [2.12.12] - 2026-07-21

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.

- **Endlosschleife / Einfrieren der Web-UI (highlighter.js)** in [static/js/highlighter.js](file:///home/user/Dokumente/GitHub/LLMWikiNG/static/js/highlighter.js): Behebung eines vollständigen Einfrierens des Webbrowsers beim Laden von Einstellungsseiten oder Seiten mit Code-Blöcken. Der `MutationObserver` triggerte sich selbst unendlich durch die DOM-Aktualisierungen von `highlightAllPending()` auf plain-text Code-Blöcken. Gefixt durch Hinzufügen einer `hl-processed` Klasse auf verarbeiteten Elementen und temporärem `disconnect()` des Observers während der Highlight-Aktualisierungen.

## [2.12.11] - 2026-07-21

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.

- **Starlette BaseHTTPMiddleware Stream-Fehler (AssertionError)** in [backend/main.py](file:///home/user/Dokumente/GitHub/LLMWikiNG/backend/main.py): Behebung eines Absturzes (`AssertionError: Unexpected message`) bei der Übertragung von SSE (Server-Sent Events) über die MCP-Schnittstelle. Die [McpApiKeyMiddleware](file:///home/user/Dokumente/GitHub/LLMWikiNG/backend/main.py#L114) wurde zu einer reinen ASGI-Middleware refaktorisiert, wodurch Streaming-Antworten unterbrechungsfrei durchgeleitet werden.
- **Session-Abhängigkeit entfernt (AssertionError)** in [backend/api/routes/pages.py](file:///home/user/Dokumente/GitHub/LLMWikiNG/backend/api/routes/pages.py): Behebung von `AssertionError: SessionMiddleware must be installed to access request.session` bei Aufruf der Suchfunktion und Einstellungsseiten. Die hartcodierten Verweise auf `request.session` wurden durch die Projekt-eigene, cookie-basierte Hilfsfunktion [get_current_user](file:///home/user/Dokumente/GitHub/LLMWikiNG/backend/api/deps.py#L27) ersetzt.

## [2.12.10] - 2026-07-19

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.

- **Dauerhaftes "Sync Recommended"-Banner nach erfolgreichem Sync** (`backend/services/sync.py`): In `set_last_sync()` führte eine Exception in `_wiki_content_hash()` zu einem `UnboundLocalError` (weil `content_hash` nie zugewiesen wurde), der von `except Exception: pass` geschluckt wurde. Der Hash wurde weder in `sync_status.json` noch in `.sync_hash` gespeichert, sodass `is_sync_needed()` bei jedem Aufruf `True` zurückgab – das Banner blieb permanent sichtbar. Fix: `content_hash` vor dem `try` mit `None` initialisieren, Hash-Speicherung nur bei erfolgreicher Berechnung. Zusätzlich wurden stille `except: pass` durch `logging` ersetzt und `_wiki_content_hash()` gegen `rglob`-Fehler (PermissionError etc.) abgesichert.

## [2.12.9] - 2026-07-19

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Neue über MCP geschriebene Seiten fehlten im Wiki-Index** (`backend/api/routes/mcp.py`, `backend/services/sync.py`): `okf_write_concept` rief `request_sync_background` ohne `force=True` auf, wodurch `do_sync(force=False)` bei `is_sync_needed() == False` den Index-Bau übersprang. Neu hinzugefügte Seiten (z. B. `mcp-server-integration.md`) landeten auf der Platte, aber nie in `index.md`. `okf_write_concept` ruft nun `request_sync_background(force=True)`; `regenerate_index` nutzt zusätzlich die un-cached Seitenliste, sodass der Index garantiert alle physisch vorhandenen Seiten enthält.
- **Falsches "Sync Recommended" nach erfolgreichem Sync** (`backend/services/sync.py`): `is_sync_needed()` verglich Datei-mtimes mit `last_sync`. Bei Zeitverschiebungen zwischen Host und Container (verschiedene Zeitzonen/Clocks) lagen Datei-mtimes in Host-Zeit nach dem in Container-Zeit gesetzten `last_sync` → UI zeigte nach dem Sync fälschlicherweise weiter "Sync empfohlen". `is_sync_needed()` nutzt nun einen **hash-basierten** Vergleich der Wiki-Inhalte (zeitverschiebungs-unabhängig); `set_last_sync` speichert den Hash und wird nach allen Schreiboperationen (`regenerate_index`, `append_okf_log`) aufgerufen.

### Added
- **Englische MCP-Server-Integrationsseite** (`wikis/main/mcp-server-integration.md`): Vollständiger Leitfaden zum Einbinden des LLMWikiNG MCP-Servers in Antigravity agy, Claude Desktop, Cursor, OpenCode und andere Agents — inkl. Per-Tool-Reference (31 Tools) und Copy-Paste-Ingest-Prompts. Über das Web-UI unter `/LLMWikiNG/wiki/main/mcp-server-integration` erreichbar.

## [2.12.8] - 2026-07-19

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **500 `TypeError: 'coroutine' object is not iterable` beim Aufrufen einzelner Wiki-Seiten** (`backend/api/routes/pages.py`): Die Route `wiki_page` (`GET /wiki/{wiki_name}/{page_name}`) war eine synchronize `def`-Funktion, rief aber das in 2.12.3 zu `async def` umgewandelte `_render_page` **ohne `await`** auf. Dadurch wurde eine Coroutine zurückgegeben, die FastAPI nicht serialisieren konnte → 500. `wiki_page` ist nun `async def` mit `await _render_page(...)`. Betroffen war jede Wiki-Seiten-URL (z. B. `/wiki/main/<page>`).

## [2.12.7] - 2026-07-19

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Version-Anzeige desynchron (hartcodiert)** (`backend/core/config.py`): `APP_VERSION` war fest auf `2.12.1` codiert, während die `VERSION`-Datei bereits höher war. Die API-Status-Antwort und das Settings-Template zeigten daher fälschlich 2.12.1. `APP_VERSION` wird nun dynamisch aus der `VERSION`-Datei gelesen (Fallback auf 2.12.7), sodass ein VERSION-Bump künftig automatisch übernommen wird.

## [2.12.6] - 2026-07-19

### Added
- **API-Key-geschützter Restart-Endpoint** (`backend/api/routes/api.py`): `POST /LLMWikiNG/api/v1/system/restart` (via `require_api_admin`) beendet den uvicorn-Worker nach kurzer Verzögerung per `SIGTERM`. Im Docker-Container (`restart: unless-stopped`) oder via Systemd/start.sh fährt der Prozess mit dem neuen Code neu hoch. Ermöglicht einen Remote-Neustart nach einem Update ohne Login-Session.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **`update.sh` restartet Container-Modus zuverlässig** (`update.sh`): Erkennt nun Container-Modus (`/.dockerenv`) und beendet PID 1 (uvicorn via `CMD python run.py`); `docker-compose` baut den Container mit dem neuen Code neu auf. Fallback-`pgrep`-Pattern wurde auf `run.py` erweitert.

## [2.12.5] - 2026-07-19

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Update hinterließ alten Code im Speicher (Coroutine-500 nach Update)** (`update.sh`, `backend/api/routes/pages.py`): `update.sh` machte `git reset --hard` + `pip install`, startete den uvicorn-Server aber **nicht** neu. Der laufende Prozess behielt den alten (fehlerhaften) Code im Speicher, sodass Bugs (z. B. der `'coroutine' object is not iterable`-500) trotz Update bestehen blieben. `update.sh` startet den Server nun am Ende sauber neu (Docker-Container via `docker restart`, sonst uvicorn-PID-Datei/`pgrep` + `start.sh`).
- **`run_update` blockierte die Event-Loop** (`backend/api/routes/pages.py`): Die Route rief `subprocess.run([update.sh], ...)` synchron in einer `async def` auf → Hänger. Nun via `await asyncio.to_thread` ausgelagert; nach dem Update wird zusätzlich ein Server-Neustart angestoßen.
- **`restart_server` robuster gemacht** (`backend/api/routes/pages.py`): Neue Hilfsfunktion `_trigger_server_restart()` beendet den uvicorn-Worker nach kurzer Verzögerung sauber per `SIGTERM` (PID-Datei bevorzugt, Fallback auf eigene PID). Im Container/Systemd fährt der Prozess mit dem neuen Code neu hoch.

### Changed
- **Settings → Update UX verbessert** (`templates/settings/update.html`, `lang/de.json`, `lang/en.json`): Hinweis klärt, dass der Server nach dem Update **automatisch** neu startet; der manuelle "Server neu starten"-Button bleibt als Fallback. `run_confirm`-Text und `restart_warning`-Text angepasst (de/en).

## [2.12.4] - 2026-07-19

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **500-Fehler beim manuellen Sync über die Web-UI** (`backend/api/routes/pages.py`, `backend/services/wiki.py`): `admin_sync` stürzte mit `TypeError: 'NoneType' object is not subscriptable` ab, weil `run_sync_async()` das Ergebnis-Dict von `do_sync()` verwarf (gab `None` zurück) und `admin_sync` anschließend `results["qmd"]` / `results["index"]` abfragte. `run_sync_async()` gibt nun das Dict `{"qmd", "index", "messages"}` korrekt zurück.

### Changed
- **Sync-Prozess vollständig async (inkl. qmd-Embedding)** (`backend/services/sync.py`, `backend/services/wiki.py`): Neu sind `run_qmd_embed_async()` und `do_sync_async()`, die den blockierenden `subprocess.run`-Aufruf von `qmd embed` über `asyncio.to_thread` auslagern. `run_sync_async()` nutzt nun `do_sync_async()`, sodass der qmd-Schritt die asyncio-Event-Loop nicht mehr einfriert (verhindert Hänger bei großen Wikis/Installationen ohne qmd).

## [2.12.3] - 2026-07-19

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Blockierende synchrone Subprozesse in Routen behoben (Hänger/Abstürze)** (`backend/api/routes/api.py`, `backend/api/routes/pages.py`, `backend/services/search.py`): Routen, die `subprocess.run` / `qmd_search` / `do_sync` synchron aufriefen, blockierten die asyncio-Event-Loop und ließen Worker hängen. Betroffene Routen sind nun `async` und lagern die blockierenden Aufrufe über `asyncio.to_thread` bzw. dedizierte Async-Helper aus:
  - `api.py`: `api_search`, `api_system_sync`, `api_system_status`, `api_update_check`, `api_update_run`
  - `pages.py`: `wiki_home`, `_render_page`, `wiki_delete`, `search`, `graph_data`, `graph_data_paginated`, `about`, `admin_sync`, `admin_update_check`, `status_dashboard`
  - `search.py`: neue `run_qmd_search_async()`-Wrapper-Funktion
- **MCP-Tools nicht awaited (Absturz)** (`backend/api/routes/mcp.py`): `okf_ingest_text` und `okf_process_pending` waren `async def`, aber FastMCP ruft Tools synchron → Coroutine wurde nie awaited (führte zu `TypeError` und Hängern). Beide sind nun reguläre `def`-Funktionen mit direktem `subprocess.run` / `do_sync`.
- **`wiki.sh` ollama ohne Timeout (Hänger bei Ingest)** (`wiki.sh`): `llm_summarize` ruft nun `timeout 110 ollama run ...` auf, um endlose Hänger bei nicht erreichbarem ollama-Server zu verhindern.
- **`status_dashboard` unsicherer/sperrender Tool-Check** (`backend/api/routes/pages.py`): `subprocess.run(["command", "-v", tool], shell=True)` ersetzt durch `shutil.which(tool)`.
- **Test-Suite hing bei `test_mcp_sse_accepts_correct_keys`** (`tests/test_mcp.py`): Der SSE-Endpunkt startet einen nie endenden Stream, der im synchronen TestClient blockiert. Der Test läuft den Request nun in einem Hintergrund-Thread mit Timeout; bei erwartetem Blockieren (kein 401) wird der Stream-Start gewertet.

### Added
- **Reverse-Proxy-Unterstützung** (`backend/main.py`): uvicorn startet nun mit `proxy_headers=True` und `forwarded_allow_ips` (Standard `*`, via `--forwarded-allow-ips` konfigurierbar). Behebt den harten 421-"Invalid Host header"-Fehler bei Zugriff über LAN-IP (z. B. 192.168.x.x) und korrigiert `X-Forwarded-*`-Handling für MCP-SSE-Clients hinter nginx/Traefik/Synology.

## [2.12.2] - 2026-07-19

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Veraltetes `utcnow()` behoben** (`backend/api/routes/mcp.py`): Die Warnung bezüglich der Verwendung des veralteten `datetime.datetime.utcnow()` wurde behoben, indem auf die zeitzonenbewusste Variante `datetime.datetime.now(datetime.timezone.utc)` migriert wurde.

### Added
- **MCP Client-Integrations-Dokumentation**: Der Setup-Prozess für MCP mit OpenCode und Antigravitys `agy` CLI wurde detailliert in der README.md dokumentiert.

## [2.12.1] - 2026-07-19

### Added
- **MCP-Server erweitert auf 31 Tools** (`backend/api/routes/mcp.py`): Das MCP-Interface kann nun alles, was auch die REST-API kann. Vollständige Paritaet zwischen API-Key und MCP-Agenten-Zugang.
  - **Wiki-Verwaltung**: `okf_create_wiki`, `okf_update_wiki`, `okf_delete_wiki`
  - **Seiten-Verwaltung**: `okf_delete_page`, `okf_export_page`, `okf_list_pending`, `okf_process_pending`, `okf_ingest_text`
  - **Wissensgraph & Lint**: `okf_graph`, `okf_lint`
  - **Rohquellen**: `okf_list_raw`
  - **System**: `okf_system_status`, `okf_system_sync`, `okf_audit_logs`, `okf_cache_stats`, `okf_cache_clear`
  - **Benutzer**: `okf_list_users`, `okf_create_user`, `okf_delete_user`
  - **API-Keys**: `okf_list_api_keys`, `okf_create_api_key`, `okf_delete_api_key`
  - **Update**: `okf_check_update`, `okf_run_update`

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **MCP Middleware las LLMWIKING_MCP_KEY als Closure-Variable** (`backend/main.py`): Die Middleware importierte `LLMWIKING_MCP_KEY` beim Start und speicherte den Wert als Closure. In Tests fuehrte ein Monkeypatch des Wertes nicht zu einer Aenderung. Fix: Middleware liest den Wert zur Laufzeit aus `core.config`.
- **MCP mcp.py Syntaxfehler** (`backend/api/routes/mcp.py`): `results[w["slug"]}` hatte eine falsche Klammer (`}` statt `]`).
- **9 MCP-Tests angepasst** (`tests/test_mcp.py`): Tests fuer `wiki_path()` Auto-Create-Verhalten, Frontmatter `timestamp`-Felder, `concept` Lowercase, `list_wikis` Auto-Discovery angepasst.

### Changed
- **MCP-Tests erweitert** (`tests/test_mcp.py`): 77 Tests in 19 Testklassen fuer alle 31 MCP-Tools.
- **conftest.py erweitert** (`tests/conftest.py`): MCP-Modul-Patching fuer `RAW_DIR`, `EXPORT_DIR`, `PROJECT_ROOT`, `DATA_DIR`, `WIKIS_ROOT`. `LLMWIKING_MCP_KEY` wird in `core.config` gepatcht statt im MCP-Modul.

---

## [2.12.0] - 2026-07-19

### Added
- **MCP-Server (Model Context Protocol)** (`backend/api/routes/mcp.py`): Vollständiger SSE-basierter MCP-Server für KI-Agenten (Cursor, Windsurf, Claude Code etc.). Ermöglicht das Lesen, Schreiben und Durchsuchen des Wikis über das Open Knowledge Format (OKF v0.1). Alle Dokumente werden als standardisiertes Markdown mit YAML-Frontmatter gespeichert.
  - 7 MCP-Tools: `okf_list_wikis`, `okf_list_pages`, `okf_read_concept`, `okf_write_concept`, `okf_search`, `okf_read_raw`, `okf_wiki_stats`
  - SSE-Transport über `GET /LLMWikiNG/mcp/sse` + `POST /LLMWikiNG/mcp/messages`
  - API-Key-Schutz via `X-API-Key` Header (konfigurierbar via `LLMWIKING_MCP_KEY` Umgebungsvariable)
  - Middleware-basierte Authentifizierung auf MCP-Routen
  - `ENABLE_MCP_SERVER` Umgebungsvariable zum Aktivieren/Deaktivieren (Default: `true`)
- **OKF v0.1 Datenmodell** – Alle Wiki-Seiten enthalten gemäß Standard ein YAML-Frontmatter mit Pflichtfeld `type` (Concept, Playbook, API-Doc, Reference etc.). Automatische Frontmatter-Generierung beim Erstellen über MCP.
- **python-frontmatter Integration** (`requirements.txt`): Sauberes Lesen/Schreiben von YAML-Frontmatter.
- **MCP-Tests** (`tests/test_mcp.py`): Umfangreiche Tests für alle 7 MCP-Tools, API-Key-Validierung, OKF-konforme Ausgabe.

### Changed
- **Architektur-Update**: LLMWikiNG ist nun ein vollwertiger MCP-Server mit OKF v0.1 nativer Unterstützung.
- **requirements.txt**: Neue Abhängigkeiten `mcp>=1.2.0`, `sse-starlette>=2.1.0`, `python-frontmatter>=1.1.0`.

---

## [2.11.2] - 2026-07-19

### Changed
- **API-Auth akzeptiert Session-Cookie als Fallback** (`backend/api/deps.py`): `get_api_user()` prüft zuerst auf API-Key (`X-API-Key` Header). Wurde keiner gesendet, wird automatisch das Session-Cookie des Browsers geprüft. Dadurch funktionieren alle JSON-API-Endpunkte (`/api/v1/*`) sowohl aus dem Browser (Session) als auch programmatisch (API-Key) – ohne separate Routes für das Frontend.
- **Wiki-Settings Inline-Edit** (`templates/settings/wikis.html`): Das Bearbeiten-Modal (Popup) wurde durch Inline-Bearbeitung direkt in der Tabellenzeile ersetzt. Beim Klick auf „Bearbeiten" werden Name und Slug durch Eingabefelder ersetzt, Speichern/Abbrechen-Buttons erscheinen in der Aktions-Spalte.
- **CSS für Inline-Edit** (`static/css/wikis.css`): Neue Styles `.wiki-row-editing`, `.wiki-inline-input`, `.wiki-inline-input-error` für den Inline-Bearbeitungs-Zustand.

### Added
- **4 session-geschützte JSON-Endpoints** (`backend/api/routes/pages.py`): `GET/POST/PUT/DELETE /settings/wikis/json` für Wiki-Verwaltung über Session-Auth (als Fallback, falls API-Key nicht verfügbar).

---

## [2.11.1] - 2026-07-19

### Added
- **System-Update API-Endpunkte** (`backend/api/routes/api.py`): Zwei neue Admin-Endpunkte für die automatisierte Update-Verwaltung über die JSON-API:
  - `GET /api/v1/system/update/check` – Prüft, ob ein Update auf GitHub verfügbar ist (vergleicht lokale VERSION mit `origin/main:VERSION`). Liefert `local_version`, `remote_version`, `update_available` und `up_to_date`.
  - `POST /api/v1/system/update/run` – Führt das komplette Update via `update.sh` aus (Backup, Git-Reset, Dependency-Install, Daten-Restore). Gibt `old_version`, `new_version`, `updated`-Status und den bereinigten Konsolen-Output zurück.
  - Beide Endpunkte sind Admin-only (erfordern API-Key mit Admin-Rechten).
- **8 neue Update-API-Tests** (`tests/test_api.py`, Klasse `TestSystemUpdateApi`): Testet Version-Check, Update-Ausführung, Admin-Berechtigung, 401 bei fehlendem Key, 403 für Editoren, 504 bei Timeout und 502 bei Git-Fehler.

---

## [2.11.0] - 2026-07-19

### Changed
- **Wiki-Verwaltung: Kartenansicht durch Tabellenansicht ersetzt** (`templates/settings/wikis.html`): Der Tab „Wikis" in den Einstellungen zeigt nun alle Wikis als übersichtliche Tabelle statt als Karten-Grid. Die Tabelle enthält Spalten für Name (inkl. Beschreibung), Slug, Seitenanzahl, Dateianzahl, Größe und Zuletzt geändert – mit Aktionen zum Öffnen, Bearbeiten und Löschen. Das Haupt-Wiki erhält eine blaue Hervorhebung. Responsive Design: Slug- und Datumsspalte werden auf Mobile ausgeblendet.
- **CSS überarbeitet** (`static/css/wikis.css`): Karten-Styles (`wiki-card`, `wiki-card-header`, etc.) entfernt und durch Tabellen-Styles (`wiki-table`, `wiki-row-main`) ersetzt. Sticky Table Header, abgerundete Ecken und Responsive-Breakpoints für Mobile.
- **Ingest-API robustheit** (`backend/api/routes/api.py`): `html2text`-Import in inneren Try/Except verschoben, damit ein fehlender Import nicht den gesamten URL-Ingest blockiert. Roher HTML-Fallback mit Regex-Tag-Strip als Alternative.
- **Temp-Verzeichnis konfigurierbar** (`backend/api/routes/api.py`): Hardcoded `PROJECT_ROOT / "backend" / "scratch"` durch konfigurierbares `SCRATCH_DIR` aus `core.config` ersetzt.

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **BUG: `html2text` Import blockierte URL-Ingest** (`backend/api/routes/api.py`): Der Import stand außerhalb des try/except-Blocks – eine ImportError warf eine Exception zum äußeren Catch, sodass der HTML-Fallback-Code nie erreicht wurde.
- **BUG: Falscher Temp-Verzeichnis-Pfad im Ingest** (`backend/api/routes/api.py`): `temp_dir` war hardcoded auf `PROJECT_ROOT / "backend" / "scratch"`, was bei nicht-standardmäßigen Installationen zu `FileNotFoundError` führte.

### Added
- **58 API-Integrationstests** (`tests/test_api.py`): Umfangreiche Testklasse mit 13 Testgruppen für Authentifizierung, Wiki-Verwaltung, Seitenverwaltung, Direkt-Ingest, Sync, Suche, Graph, Statistiken, Lint, Benutzerverwaltung, API-Key-Verwaltung, System-API, Raw-Ingest und E2E-Integration.

---

## [2.10.0] - 2026-07-18

### Added
- **Umfangreiche Testsuite (285 Tests)**: 18 pytest-Testdateien mit 2667 Zeilen unter `tests/`. Testet Security, Config, Storage, Cache, Wiki-Service, Suche, Graph, Lint, Sync, Markdown, Audit, Editor, Analytics, Backup, E-Mail, FastAPI-App und API-Routen. Gemeinsames Fixture-Setup in `conftest.py` mit isoliertem Temp-Verzeichnis und Monkeypatching aller Service-Module.
- **Wiki-Verwaltung (Settings-Tab)**: Vollständig überarbeiteter Tab „Wikis" in den Einstellungen mit eigener CSS-Datei (`static/css/wikis.css`), responsiver Kartenansicht aller Wikis und Gesamtstatistik-Leiste (Wikis, Seiten, Dateien, Gesamtgröße).
- **Wiki-Metadaten erweitert**: `list_wikis()` liefert nun zusätzlich `file_count` (Gesamtzahl aller Dateien) und `last_modified` (Datum der letzten Änderung) pro Wiki.
- **Wiki-Bearbeitung via API**: Neuer `PUT /api/v1/wikis/{slug}` Endpoint zum Ändern von Name, Beschreibung und Slug eines bestehenden Wikis inkl. Verzeichnis-Umbenennung.
- **Wiki-Löschen (zentrale Funktion)**: Neue `delete_wiki()` Funktion in `config.py` als zentrale Anlaufstelle für das Löschen von Wikis (Verzeichnis + wikis.json-Eintrag).
- **Auto-Slug beim Erstellen**: Beim Tippen des Wiki-Namens wird der Slug automatisch generiert (inkl. Umlaut-Auflösung).
- **Bearbeiten-Modal**: Modales Fenster zum Bearbeiten von Name, Slug und Beschreibung direkt in der Wiki-Verwaltung.
- **Gesamtstatistik**: Kopfzeile zeigt aggregierte Werte aller Wikis (Seiten, Dateien, Größe).

### Changed
- **CSS-Modularisierung**: Wiki-Verwaltung-Styles in eigenständige Datei `static/css/wikis.css` ausgelagert.
- **API-Refactoring**: DELETE-Endpoint nutzt nun zentrale `delete_wiki()` Funktion statt Inline-Logik.

## [2.9.0] - 2026-07-18

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Übersetzung des Audit-Logbuchs (i18n)**: Harte deutsche Strings im Audit-Logbuch-Template (`templates/audit.html`) wurden durch Lokalisierungs-Platzhalter (`_()`) ersetzt, um die vollständige Unterstützung der englischen Sprache im Admin-Bereich zu gewährleisten.
- **Fehlerbereinigung (Jinja2 TypeError)**: Behebung eines Absturzes im Template-Rendering durch fehlerhafte Parameterübergabe in Übersetzungsmethoden.

### Refactored
- **Modulare Einstellungs-Seite**: Das Einstellungen-Template wurde in separate, wiederverwendbare HTML-Dateien unter `templates/settings/` aufgeteilt, um die Wartbarkeit zu verbessern, und das Design optisch aufgewertet.

## [2.8.0] - 2026-07-18

### Added
- **Erweitertes Audit-Logging**: Alle Systemaktionen inklusive Suchanfragen (`search`), Ingest (`ingest`) werden nun protokolliert.
- **Kategorien-System für Audit-Logs**: Per-Category Enable/Disable, Logbuch ersetzt durch umfassendes Audit-Log, neues Dashboard Widget.
- **Settings-Erweiterung**: Neue Audit-Config-Optionen zum individuellen An/Abschalten einzelner Kategorien oder global.




## [2.7.0] – 2026-07-18

### Added
- **Sicherheits-Audit-Logging (SQLite-basiert)**: Vollständige Audit-Trail-Implementierung zur lückenlosen Aufzeichnung aller sicherheitsrelevanten Aktionen (Logins, Logout, Benutzerverwaltung, API-Key-Aktionen, Seitenänderungen, Exporte, Wiki-Erstellungen und Logbuch-Bereinigungen).
- **IPv4- & IPv6-Protokollierung**: Erfasst die Client-IP-Adresse des Anfordernden sowie den User-Agent für verbesserte Nachvollziehbarkeit.
- **Admin-Oberfläche für Audit-Logs (`/audit`)**: Eine neue, exklusiv für Administratoren sichtbare Weboberfläche mit Filtermöglichkeiten nach Aktion, Benutzer und Zeiträumen, Paginierung und Pruning-Optionen (Löschen nach Jahr/Monat) mit Bestätigungsabfrage (`static/js/audit.js`, `static/css/audit.css`).
- **Pruning-Funktion für alte Logs**: Logdaten werden standardmäßig unbegrenzt gespeichert, können jedoch nach Jahr/Monat über die Admin-Oberfläche bereinigt werden.
- **API-Schnittstelle für Audit-Logs**: Ein neuer Endpunkt `/api/v1/system/audit` (abrufbar mittels Admin-API-Key) liefert die Logdaten strukturiert als JSON zurück.

---

## [2.6.3] – 2026-07-18

### Added
- **Cross-Wiki-Suche (Mehrere Wikis durchsuchen)**: Die Suchfunktion wurde um die Option erweitert, entweder ein bestimmtes Wiki auszuwählen oder alle Wikis gleichzeitig zu durchsuchen (Cross-Wiki-Search). Die Benutzeroberfläche verfügt nun über ein entsprechendes Auswahlfeld und zeigt bei den Suchtreffern an, aus welchem Wiki sie stammen.
- **Extra JS-Datei für Suche (`static/js/search.js`)**: Der JavaScript-Code für die Suchinteraktionen wurde in eine eigene Datei ausgelagert. Diese bietet Tastatur-Navigation (Pfeiltasten zum Wechseln, Enter zum Öffnen) sowie Fokus-Shortcuts für bessere Usability.
- **Schnittstellen-Erweiterung in der API**: Der Search-Endpunkt `/api/v1/search` unterstützt nun die Übergabe von `wiki=all` bzw. filterspezifischen Wiki-Parametern zur Steuerung des Suchbereichs.

---

## [2.6.2] – 2026-07-18

### Changed
- **Konfigurierbare Docker-Volume-Pfade (`docker-compose.yml`)**: Einführung der Umgebungsvariable `${DOCKER_VOLUME_BASE}` (Standardwert: `/volume1/docker/llmwiking`) für Volume-Mounts. Dies ermöglicht lokale Ausführung mit relativen Pfaden (z.B. über eine lokale `.env` mit `DOCKER_VOLUME_BASE=.`) bei gleichzeitiger direkter Out-of-the-Box-Kompatibilität mit **UGreen NAS (UGOS)**.
- **Fehlerbehebung bei Docker-Volume-Instruktion (`Dockerfile`)**: Die Datei `config.json` wurde aus der `VOLUME`-Instruktion im Dockerfile entfernt, da das Deklarieren einzelner Dateien als Dockerfile-Volume auf Host-Systemen zu Mount-Konflikten führt.

---

## [2.6.1] – 2026-07-17

### Security: Auslagerung des Export-Verzeichnisses auf Host-Volumes

#### Changed
- **Daten-Persistierung (`Dockerfile` & `docker-compose.yml`)**: Das Verzeichnis `/app/output_docs` (in dem alle exportierten Dokumente und Berichte abgelegt werden) wurde als persistentes Volume hinzugefügt. Es sind nun alle schreibbaren Ordner der Applikation vollständig vom Container entkoppelt und auf das Host-Dateisystem verlagert.

---

## [2.6.0] – 2026-07-17


### Security: Vollständige Daten-Persistierung aller schreibbaren Verzeichnisse

#### Changed
- **Verzeichnis-Volumes (`Dockerfile` & `docker-compose.yml`)**: Die Ordner `/app/raw` (für hochgeladene, rohe Quelltexte) und `/app/config.json` (für globale SMTP- und Theme-Konfigurationen) wurden zusätzlich als persistente Volumes deklariert. Somit sind nun alle beschreibbaren Verzeichnisse und Konfigurationsdateien vollständig vor Datenverlust geschützt.

---

## [2.5.9] – 2026-07-17


### Security: Vordefinierte Volumes im Docker-Image zur GUI-Auto-Erkennung

#### Added
- **Volume-Auto-Erkennung (`Dockerfile`)**: Die Instruktion `VOLUME ["/app/data", "/app/wikis"]` im Dockerfile integriert. Beim Importieren des exportierten Images auf NAS-Systemen (wie Ugreen UGOS oder Synology DSM) werden die persistenten Daten- und Wiki-Verzeichnisse nun vollautomatisch in der grafischen Benutzeroberfläche erkannt und zur Host-Pfadzuweisung vorgeschlagen.

---

## [2.5.8] – 2026-07-17


### Fixes: Volumes für Ugreen NAS (UGOS) Dateistruktur angepasst

#### Changed
- **NAS-Kompatibilität (`docker-compose.yml`)**: Die Pfade für die Docker-Volumes wurden auf absolute Pfade unter `/volume1/docker/llmwiking/data` und `/volume1/docker/llmwiking/wikis` umgestellt. Dies entspricht der Standard-Verzeichnisstruktur von Ugreen NAS-Systemen (UGOS) zur persistenten Ablage von Container-Daten.

---

## [2.5.7] – 2026-07-17


### Fixes: Host-Volumes für persistente Datenhaltung integriert

#### Changed
- **Daten-Persistierung (`docker-compose.yml`)**: Volumes-Mounts für die Ordner `./data` (Benutzerdatenbanken, API-Keys, Sync-Status) und `./wikis` (Wiki-Beiträge) hinzugefügt. Verhindert jeglichen Datenverlust bei Container-Neustarts, da die App-Zustände und Inhalte nun sicher auf dem Host-Dateisystem gespeichert werden.

---

## [2.5.6] – 2026-07-17


### Fixes: Fehlender Import-Crash in Sync-Logik behoben

#### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Datenbank-Import in Sync-Logik (`backend/services/sync.py`)**: Fehlenden Import von `DATA_DIR` aus `core.config` am Dateianfang ergänzt. Behebt einen fatalen `NameError` beim Initialisieren der persistenten Statusdatei, der beim Starten eines Syncs oder Laden von Seiten zu einem Absturz der gesamten Web-App führte.

---

## [2.5.5] – 2026-07-17


### Fixes: Persistierung des Synchronisations-Status

#### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Synchronisations-Status (`backend/services/sync.py`)**: Der Zeitpunkt des letzten erfolgreichen Syncs (`LAST_SYNC_TIME`) wird nun persistent in der Datei `data/sync_status.json` gespeichert. Zuvor lag dieser Wert flüchtig im Arbeitsspeicher, was dazu führte, dass nach jedem automatischen Server-Reload (z. B. nach Updates) erneut der Banner *"Sync Recommended"* eingeblendet wurde, obwohl der Sync erfolgreich war.

---

## [2.5.4] – 2026-07-17


### Security: API-Key Erstellung mit Benutzer-Zuweisung

#### Added
- **Benutzer-Dropdown bei API-Key Erstellung (`templates/settings.html`)**: Admins können nun beim Generieren eines neuen API-Schlüssels über ein Dropdown-Menü explizit auswählen, welchem registrierten Benutzer der Schlüssel zugewiesen werden soll (standardmäßig vorausgewählt ist der aktuell angemeldete Admin).
- **Zuweisungs-Spalte in API-Key Liste (`templates/settings.html`)**: Die API-Key Tabelle zeigt nun an, welchem Benutzer (inkl. Rolle) der jeweilige Schlüssel zugeordnet ist.

#### Changed
- **API-Key Controller (`backend/api/routes/auth.py`)**: Endpunkt `/api-keys` liest nun die `user_id` aus den Formulardaten aus und weist diese dem erzeugten API-Key zu, anstatt hartcodiert die ID des aktuell angemeldeten Administrators einzutragen.

---

## [2.5.3] – 2026-07-17


### Fixes: API-Key Deletion, Multiwiki Ingest & Sync

#### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **API-Key Deletion (`backend/api/routes/auth.py`)**: Endpunkt `/api-keys/{key_id}/delete` von `GET` auf `POST` geändert. Behebt den `405 Method Not Allowed`-Fehler beim Löschen alter API-Keys über das Einstellungs-Formular.
- **Multiwiki Synchronisation (`backend/services/sync.py`)**: `run_qmd_embed()` erhält nun das Zielwiki als Argument und setzt die Umgebungsvariablen `WIKI_DIR` und `COLLECTION_NAME` passend für das jeweilige Wiki-Verzeichnis auf, um korrekte Embeddings zu generieren.
- **Manage Sources / Ingest (`backend/api/routes/pages.py` & `templates/ingest.html`)**: Ingest-Schnittstellen (Datei, Text, Später merken) auf Multiwiki-Struktur angepasst. Die Benutzeroberfläche bietet nun in allen Reitern ein Dropdown zur Auswahl des Ziel-Wikis. Das Backend liest dieses aus und spielt die Quellen direkt in das ausgewählte Wiki.

---

## [2.5.2] – 2026-07-17


### Dokumentation: Neue Sicherheitsseite in Web-Docs integriert

#### Changed
- **Web-Dokumentation (`templates/docs.html` / `templates/docs_de.html`)**: Neue Sektion " Cryptographic Secret (LLMWIKI_SECRET)" bzw. " Kryptografisches Geheimnis (LLMWIKI_SECRET)" hinzugefügt. Beschreibt die Verwaltung über die Web-Oberfläche, die neue config-basierte Persistenz, das Risiko von API-Key-Ungültigkeit nach Rotationen und die Schritte zur Migration von Altsystemen.

---

## [2.5.1] – 2026-07-17


### Dokumentation: Vorgehensweise nach Änderung des System-Secrets

#### Changed
- **`README.md`**: Detaillierte Schritt-für-Schritt-Anleitung ergänzt, was nach einer Geheimnis-Rotation (Secret-Wechsel) oder bei der Migration von Bestands-Installationen mit altem Secret aus `docker-compose.yml` zu beachten und auszuführen ist (Re-Login, Löschung alter Keys, Aktualisierung von Skripten).

---

## [2.5.0] – 2026-07-17


### Security: Vollständige Migration des System-Secrets in die Config-Struktur

#### Removed
- **Geheimnis-Skript (`change_secret.sh`)**: Skript vollständig gelöscht, da die Rotation des Secrets nun sicher und direkt über die Weboberfläche in den Einstellungen gesteuert wird.
- **Docker-Compose Secret Variable**: Umgebungsvariable `LLMWIKI_SECRET` in der `docker-compose.yml` gelöscht. Das Geheimnis wird nicht mehr über Umgebungsvariablen an Container übergeben, sondern ausschließlich über die persistenten App-Daten verwaltet.

#### Changed
- **Dokumentation (Changelog, README, Über)**: Alle Verweise auf `change_secret.sh` und docker-basierte Secret-Konfigurationen gelöscht und durch die neue Web-Steuerung und config-basierte Persistenz unter Einstellungen -> Backup & Restore ersetzt.

---

## [2.4.9] – 2026-07-17


### Security: Persistierung & Steuerung des System-Secrets (LLMWIKI_SECRET)

#### Added
- **System-Secret-Management im Einstellungs-Menü (`templates/settings.html`)**: Neue Steuerungs-Karte im "Backup & Restore"-Tab. Ermöglicht nach Eingabe des Administratorpassworts das Anzeigen oder das sichere Neugenerieren des System-Geheimnisses direkt über die Web-Oberfläche.
- **System-Secret Endpoints (`backend/api/routes/auth.py`)**: Endpunkte `/system-secret/reveal` und `/system-secret/regenerate` unter Administrator-Berechtigungsschutz hinzugefügt.

#### Changed
- **Persistierung in `config.json` (`backend/core/security.py`)**: Das kryptografische System-Secret (`LLMWIKI_SECRET`) wird nun prioritär aus der persistenten `config.json` (Schlüssel `secret_key`) geladen und dort bei Erstgenerierung sicher abgelegt. Dies verhindert jeglichen Daten- und Entschlüsselungsverlust bei Updates über die Weboberfläche (Git Pulls).

---

## [2.4.8] – 2026-07-17


### Fixes: API-Key Reveal Passwort-Validierung & UI Einstellungs-Tabs

#### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **API-Key Reveal Decryption Error Handling (`backend/api/routes/auth.py`)**: Fehlermeldungen bei der Passwort-Verifizierung für API-Keys verfeinert. Tritt ein Fehler bei der Schlüssel-Entschlüsselung auf (z.B. durch Rotation des System-Secrets `LLMWIKI_SECRET`), wird nun eine präzise Fehlermeldung ausgegeben, anstatt fälschlicherweise "Ungültiges Passwort" anzuzeigen.

#### Changed
- **Einstellungsseiten (`templates/settings.html`)**: Layouts für *Benutzerverwaltung* und *API-Schlüssel* überarbeitet. Tabellen haben nun abgerundete Ecken, Statuselemente nutzen farbige Badges (Erfolgreich/Inaktiv/Admin/Editor) und Actions verwenden ansprechendere Symbole. Duplikate im HTML-Markup wurden bereinigt.

---

## [2.4.7] – 2026-07-17


### WebUI: Optimierung der Registrierungsseite & Verifizierung des Update-Backups

#### Changed
- **Registrierungserfolgseite (`templates/register_success.html`)**: Layout-Design überarbeitet mit besseren Grid-Spalten, klarem Warnbereich und modernem Card-Shadow.
- **Lokalisierungstexte (`lang/de.json` / `lang/en.json`)**: Erklärungstext aktualisiert um den Hinweis, dass der API-Key jederzeit nachträglich in den Einstellungen nach Eingabe des Benutzerpassworts sichtbar gemacht werden kann.
- **Sicherheitsprüfung Update-Skript (`update.sh`)**: Das Update-Skript sichert das komplette Projektverzeichnis (inkl. Configs und Nutzer-DBs unter `data/`) vor einem Git-Reset in ein timestamp-basiertes Verzeichnis unter `/tmp` und stellt diese Daten danach automatisch wieder her. Dies gewährleistet, dass keine Dateien durch Git-Updates verloren gehen.

---

## [2.4.6] – 2026-07-17


### Knowledge Graph – CSS Modularisierung & Layout-Optimierung

#### Added
- **`static/css/graph.css` (neu)**: Alle Stile für die Wissensgraph-Seite wurden in eine eigene CSS-Datei ausgelagert. Dies umfasst feste Layouts für Header, Toolbar, Wiki-Switcher, Suche, Tag-Filter, Canvas-Container, Zoom-Controls, Stats-Overlay und das Knoten-Detail-Panel.
- **Emoji- & Icon-Sizing**: Feste Größen und Layout-Regeln für alle SVGs und Emojis, um übergroße Symbole und UI-Verschiebungen zu verhindern.

#### Changed
- **`templates/base.html`**: `{% block head %}` hinzugefügt, damit einzelne Seiten spezifische Stylesheets vor dem Body laden können.
- **`templates/graph.html`**: Komplett bereinigt von Tailwind-Utility-Klassen und inline-Style-Anweisungen. Nutzt nun die semantischen Klassen aus `graph.css`.
- **`static/js/graph.js`**: Element-Klasseninteraktionen angepasst, um die Zustände (`is-visible`, `is-active`, `is-hidden`) der neuen `graph.css` statt inline/Tailwind-Klassen zu steuern.

---

## [2.4.5] – 2026-07-17


### Knowledge Graph – vollständig überarbeitete Seite

#### Added
- **Wiki-Switcher im Graph**: Dropdown in der Graph-Toolbar erlaubt direkten Wiki-Wechsel, ohne die Seite zu verlassen. Die URL wird aktualisiert und der Graph für das neue Wiki geladen.
- **Knoten-Suche**: Neues Suchfeld in der Toolbar – tippt man einen Begriff, springt die Ansicht sofort zum passenden Knoten, markiert ihn und öffnet das Detail-Panel. `Escape` setzt die Suche zurück.
- **Tag-Filter-Leiste**: Unter der Toolbar erscheint automatisch eine Leiste mit allen im Wiki vorhandenen Tags als Pill-Buttons. Klick auf einen Tag filtert den Graph auf Seiten dieses Tags; „Alle" zeigt wieder den vollständigen Graphen.
- **Knoten-Detail-Panel**: Seitliches Slide-in-Panel nach Klick auf einen Knoten – zeigt Titel, Gruppe, Anzahl direkter Verbindungen und einen direkten „Seite öffnen"-Link.
- **Stats-Overlay**: Kleines transparentes Panel oben links zeigt laufend die Anzahl der Knoten, Kanten und – bei Selektion – den Namen des gewählten Knotens.
- **Zoom-Buttons**: Zwei Zoom-In/Zoom-Out-Buttons unten links im Canvas ermöglichen Zoomen per Mausklick (ergänzend zum Mausrad).
- **Vollbild-Modus**: Neuer Button öffnet den Graph-Container im Browser-Vollbild (`requestFullscreen`); Icon wechselt zwischen Expand/Compress; Layout passt sich automatisch an.
- **Aufklappbare Bedienungshinweise**: Der Instruktionsblock ist jetzt ein `<details>`-Element – standardmäßig zugeklappt, damit der Graph mehr Platz hat. Zwei neue Hinweise für Suche und Tag-Filter ergänzt.
- **Neue i18n-Schlüssel** (`de.json` / `en.json`): `wiki_select_label`, `search_placeholder`, `fullscreen_button`, `tag_filter_label`, `filter_label`, `filter_all`, `canvas_aria`, `stat_nodes`, `stat_edges`, `stat_selected`, `detail_connections`, `detail_open`, `zoom_in`, `zoom_out`, `double_click_hint_inline`, `instruction_search`, `instruction_tag`.

#### Changed
- **`templates/graph.html`**: Vollständig neu aufgebaut – Toolbar mit Wiki-Switcher, Suche, Reset, Fullscreen; Tag-Filter-Leiste; Stats-Overlay; Zoom-Controls; Knoten-Detail-Panel; Credit + Inline-Hinweis unter dem Canvas.
- **`static/js/graph.js`**: Modularisiert in `initWikiSwitcher()`, `initSearch()`, `initZoomButtons()`, `initFullscreen()`, `buildTagBar()`, `applyTagFilter()`, `openDetailPanel()`, `closeDetailPanel()`, `updateStatsOverlay()`; vollständige Node-/Edge-Listen (`_allNodes`, `_allEdges`) für clientseitige Filter ohne Netzwerk-Requests.

---

## [2.4.4] – 2026-07-17


### Performance: Lazy Loading im Graph & Index-Caching für große Wikis

#### Added
- **In-Memory-Cache (`services/cache.py`)**: Neues zentrales Cache-Modul `WikiCache` – thread-sicher (RLock), mit mtime-Fingerabdruck-Invalidierung aller `.md`-Dateien (nur `stat()`, kein Datei-Read). Globale Singleton-Instanz, kein externer Cache-Server nötig. TTL-Fallback (300 s) als Sicherheitsnetz.
- **Index-Caching (`services/wiki.py`)**: `get_all_wiki_pages()` ist jetzt gecacht. Bei 1.000 Seiten spart das ca. 500 ms Disk-I/O pro API-Request. Disk-Read-Logik ausgelagert in `_get_all_wiki_pages_uncached()`.
- **Graph-Caching (`services/graph.py`)**: `build_graph_data()` ist jetzt gecacht (Key `graph:<wiki>`). Neue Funktion `build_graph_data_paginated()` liefert paginierte Graph-Daten (Seiten à max. 1.000 Knoten, optional mit Tag-Filter).
- **Paginierter Graph-Endpunkt**: Neuer Route `GET /graph/data/paginated?wiki=&page=&page_size=&tag=` in `pages.py` sowie `GET /api/v1/wikis/{wiki}/graph/paginated` in `api.py`.
- **Cache-Admin-Endpunkte (`api.py`)**: `GET /api/v1/cache/stats` und `POST /api/v1/cache/clear` (jeweils nur für Admin-Keys) zur Überwachung und manuellen Invalidierung des In-Memory-Caches.
- **Lazy Loading im Knowledge Graph (Frontend)**: `graph.js` lädt die ersten 200 Knoten sofort (Graph ist sofort sichtbar), alle weiteren Seiten werden asynchron im Hintergrund nachgeladen. Ein Progress-Badge zeigt „X / Y Knoten geladen" an und blendet sich nach Abschluss aus.
- **Barnes-Hut Quadtree (`graph-engine.js`)**: Physik-Simulation wechselt bei mehr als 100 Knoten von O(n²) auf O(n log n) Barnes-Hut-Approximation (konfigurierbar via `barnesHutThreshold`). Massive Geschwindigkeitsverbesserung bei 500+ Knoten.
- **Viewport Culling (`graph-engine.js`)**: Knoten und Kanten außerhalb des sichtbaren Bereichs werden übersprungen – kein unnötiges Rendern bei großen Graphen und kleinem Zoom.
- **Level-of-Detail / LOD (`graph-engine.js`)**: Drei Render-Stufen je nach Zoom-Faktor: Voll (Labels + Rechtecke), Medium (Rechtecke ohne Labels), Ultra-LOD (einfache Punkte). Hält die FPS auch bei 1.000+ Knoten stabil.
- **Lazy-Render / Dirty-Flag (`graph-engine.js`)**: `requestAnimationFrame`-Schleife rendert nur noch, wenn Simulation aktiv, Interaktion stattfindet oder das `_dirty`-Flag gesetzt ist. Kein unnötiges Rendern im Ruhezustand.
- **Kanten-Batching (`graph-engine.js`)**: Gleichfarbige Standardkanten werden in einem einzigen `ctx.beginPath()`/`ctx.stroke()`-Block gezeichnet – deutlich weniger Canvas-State-Wechsel.
- **Fade-in für nachgeladene Knoten (`graph-engine.js`)**: Neu hinzugeladene Knoten (via `appendData()`) blenden sanft ein statt abrupt zu erscheinen.

#### Changed
- **Cache-Invalidierung nach Sync (`services/sync.py`)**: `do_sync()` invalidiert zu Beginn sofort die Cache-Einträge `pages:<wiki>` und `graph:<wiki>`, damit nach einem Sync keine veralteten Daten ausgeliefert werden.
- **`graph-engine.js`**: Neue öffentliche Methode `appendData(data)` zum inkrementellen Hinzufügen von Knoten und Kanten ohne Neustart der Simulation.

---

## [2.4.3] – 2026-07-16


### WebUI-Server-Neustart & Robusterer Daten-Erhalt bei Updates

#### Added
- **Webserver-Neustart in WebUI**: Nach einem Update wird im Log-Bereich der Settings ein Button angezeigt, mit dem der Webserver direkt aus der GUI heraus neu gestartet werden kann (beendet den Python-Prozess sauber; im Docker-Container führt `restart: always` zum automatischen Booten).

#### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Robusterer Daten-Erhalt bei Updates**: Die Benutzer-Datenbanken (`data/users.json`, `data/api_keys.json`) und die `config.json` werden nun vor Git-Operationen im Update-Skript explizit in das Backup gesichert und danach wiederhergestellt, um Datenverlust beim Überschreiben oder Stashen vollkommen auszuschließen.

---

## [2.4.2] – 2026-07-16

### Custom Scrollbars & Erweiterte Netzwerk-Ingest Dokumentation

#### Added
- **Custom Scrollbar Styling**: CSS-Scrollbars wurden global für das gesamte Web-Interface (inklusive Codeblöcken und Pre-Elementen) hinzugefügt, um ein einheitliches Tokyo-Night/Blue-Violet Design über alle Browser (Chrome, Safari, Firefox) hinweg zu gewährleisten.
- **Erweiterte Ingest-Dokumentation**: README.md, about.html und about_de.html wurden um detaillierte Erklärungen zum direkten Netzwerk-Ingest über die HTTP-API (mit curl-Beispiel) und der sicheren API-Key-Recovery-Modalitäten erweitert.

---

## [2.4.1] – 2026-07-16

### Lizenz-Refactoring & API-Key Recovery unter Settings

#### Added
- **API-Key nachträglich anzeigen**: Administratoren können ab jetzt ihre generierten API-Schlüssel direkt unter *Einstellungen* -> *API-Keys* einsehen. Zum Schutz der Keys ist dies nur nach Verifizierung des eigenen Passworts (Argon2) über ein sicheres Overlay-Modal möglich.
- **Verschlüsselte Key-Speicherung**: Generierte API-Schlüssel werden ab jetzt zusätzlich umkehrbar verschlüsselt (`encrypted_key` in `api_keys.json`) via `itsdangerous` mit dem System-Secret gesichert, um eine spätere Anzeige nach Passworteingabe zu ermöglichen. Der SHA-256-Hash bleibt für schnelle API-Validierungen erhalten.
- **Kopier-Fallback (HTTP/HTTPS)**: Ein robuster Zwischenablage-Fallback mit einem unsichtbaren Textarea-Element wurde für den API-Key-Kopiervorgang implementiert. Dies stellt sicher, dass das Kopieren des API-Schlüssels auch in unsicheren Netzwerk-Kontexten (HTTP) fehlerfrei funktioniert, wenn die moderne `navigator.clipboard`-API vom Browser blockiert wird.
- **Hilfsskript für Geheimnisse (`change_secret.sh`)**: Neues Tool zur einfachen, automatischen Generierung eines neuen kryptografischen Secrets (`LLMWIKI_SECRET`) in der `docker-compose.yml`, um Standard-Credentials leicht anpassen zu können.


#### Changed
- **Lizenzmodell auf AGPL-3.0 umgestellt**: Das gesamte Projekt (inkl. der neu geschriebenen Canvas-Graph-Engine) wurde vollständig unter die **GNU Affero General Public License v3.0 (AGPL-3.0)** gestellt. Alle Lizenzerklärungen (`LICENSE`, `README.md`, Übersetzungstabellen sowie die Über-Seiten `about.html` / `about_de.html`) wurden entsprechend aktualisiert.

---

## [2.4.0] – 2026-07-16

### Wissensgraph: vis-network durch eigene Vanilla-JS Canvas-Engine ersetzt (−632 KB)


#### Changed
- **Wissensgraph vollständig neu implementiert**: Die externe `vis-network`-Bibliothek (632 KB, Apache-2.0/MIT) wurde komplett entfernt und durch eine eigene, abhängigkeitsfreie Canvas-Graph-Engine in reinem JavaScript ersetzt. Das Seitengewicht der Graph-Seite sinkt um **über 95 %**.
- **`static/js/graph-engine.js`** (neu): Vollständige `GraphEngine`-Klasse mit Force-Directed-Simulation (Repulsion O(n²), Federkraft, Zentralkraft), Canvas-2D-Rendering, O(1)-Node-Lookup via `Map`, korrekter Pfeilspitzen-Geometrie an Node-Rändern und `ctx.roundRect()`-Support.
- **`static/js/graph.js`** (überarbeitet): Nutzt nun `import { GraphEngine }` statt globales `vis`-Objekt; enthält Fehlerbehandlung und zeigt Lademeldung bei Netzwerkfehler.
- **`templates/graph.html`**: `<div id="network">` durch `<canvas id="network">` ersetzt; `vis-network.min.js`-Script-Tag entfernt.
- **`lang/de.json` / `lang/en.json`**: `graph.credit` und `vis_network_*`-Schlüssel auf eigene Engine aktualisiert.
- **`templates/about.html` / `about_de.html`**: Feature-Beschreibung, Projektstruktur-Baum und Drittanbieter-Lizenzabschnitt auf Canvas-Engine aktualisiert.

#### Added (Engine-Features gegenüber vis-network)
- **Pointer Events** (statt `mousedown`/`touchstart`) → voller Touch- & Stylus-Support ohne weitere Anpassungen
- **`ResizeObserver`** → Canvas-Auflösung passt sich automatisch an HiDPI-Displays und Fenstergrößenänderungen an (Device Pixel Ratio)
- **HTML-Tooltip-Div** mit Glassmorphism-Stil (absolut positioniert, kein DOM-Overhead pro Knoten)
- **Spiralen-Startlayout** verhindert initiale Knoten-Überlagerungen
- **`destroy()`-Methode** zum sauberen Freigeben von `requestAnimationFrame` und `ResizeObserver`
- **Fehlerbehandlung** in `graph.js`: Bei API-Fehlern wird eine Fehlermeldung im Ladebereich angezeigt

#### Removed
- **`static/vis-network.min.js`** (632 KB) – vollständig gelöscht

---

## [2.3.0] – 2026-07-15

### Backup & Restore, Docker-Optimierungen, private Updates & i18n

#### Added
- **Backup & Restore System**: Vollständig integriertes Sicherungssystem im Settings-Tab (`/settings?tab=backup`). Erzeugt komprimierte `.tar.xz`-Archive (XZ-Format) mit allen Wikis, Rohquellen, Benutzerkonten und Einstellungen und erlaubt deren Wiederherstellung direkt über die WebUI.
- **Docker-Optimierungen**: Dockerfile auf `python:3-slim` (immer aktuellste Python-Version) aktualisiert und docker-compose.yml zur vollständigen Kapselung aller Daten innerhalb des Containers vorkonfiguriert (keine Host-Dateimounts nötig).
- **Private Repository-Unterstützung**: Das Update-Skript (`update.sh`) unterstützt nun die Authentifizierung über `GITHUB_TOKEN` (Personal Access Tokens), um Updates auch für unveröffentlichte/private Repositories via WebUI oder Terminal zu ermöglichen.
- **Vollständige i18n-Lokalisierung**: Das Registrierungssystem, die Erfolgsseite und alle Sicherheitseinstellungen wurden komplett für Deutsch und Englisch lokalisiert.
- **Zweisprachige Dokumentation**: Über-Seite (`/about`) und Dokumentation (`/docs`) liegen nun in separaten, sprachabhängigen Versionen vor (`about_de.html`/`docs_de.html` und `about.html`/`docs.html`).

---

## [2.2.0] – 2026-07-14

### Registrierungssystem, Setup-Redirection, Auto-API-Key & Settings

#### Added
- **Benutzerregistrierung** (`/register`): Komplett neues Registrierungssystem inklusive Template (`templates/register.html`) für die Ersteinrichtung und optionale weitere Registrierungen.
- **Auto-API-Key Generierung**: Bei erfolgreicher Registrierung wird für den Benutzer vollautomatisch ein Standard-API-Key erzeugt und einmalig im Klartext auf der Erfolgsseite (`templates/register_success.html`) präsentiert.
- **Deaktivierbare Registrierung**: Administratoren können die Benutzerregistrierung in den Einstellungen (`/settings` -> Checkbox „Registrierung neuer Benutzer erlauben“) aktivieren/deaktivieren. Der Wert wird in `config.json` gesichert.
- **Sicherheits-Automatik**: Nach der Registrierung des ersten Benutzers (der automatisch als `admin` angelegt wird) schaltet das System die Registrierung in der Config automatisch ab, um unbefugten Zugriff zu verhindern.

#### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Setup-Umleitung**: Wenn noch keine Benutzer in der Datenbank existieren, wird jeder Aufruf der Login-Seiten oder passwortgeschützten Pfade nun intelligent direkt auf die Registrierungsseite geleitet.

---

## [2.1.0] – 2026-07-14

### CLI-Ingest-Client, Direkte Wiki-APIs, Link-Bugfixes & Spenden-Button

#### Added
- **Interaktiver CLI Ingest- & Such-Client** (`tools/api_ingest_client.py`): Ein mächtiges CLI-Skript, das als Fernbedienung dient, um interaktiv Wikis auszuwählen und Dateien, URLs oder Texte direkt über die API einzuspielen oder zu durchsuchen.
- **Direkte Wiki-API-Endpunkte** (`/wiki/{wiki_name}/api/ingest` & `/wiki/{wiki_name}/api/sync`): Unterstützt direkte Datei-Uploads, URL-Downloads und Text-Eingaben für spezifische Wikis.
- **Release-Bereinigungs-Skript** (`clean_release.sh`): Skript zum automatischen Löschen aller Testdaten (Exporte, Test-Wikis, Nutzer und API-Keys zurücksetzen) vor Pushs auf GitHub.
- **Unterstützungshinweis & Donate-Button**: Gelber Donate-Button oben rechts sowie Support-Aufruf im README und der Über-Seite.

#### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Link-Parsing Bugfix**: Relative Link-Präfixe wie `./` und `../` werden im Link-Extractor nun korrekt abgeschnitten, sodass Kanten im Wissensgraphen gezeichnet und Links vom Linter richtig verarbeitet werden.
- **API-Key Performance**: Das Aktualisieren von `last_used` bei API-Zugriffen erfolgt nun blockierungsfrei im Hintergrund (FastAPI BackgroundTasks).
- **Fehlerseiten-Konflikt**: API-Fehlermeldungen werden nun stets als strukturiertes JSON statt als gerenderte HTML-Seite zurückgegeben.

---

## [2.0.0] – 2026-07-14

### Vollständiger FastAPI-Rewrite, Multi-Wiki, Auth & Tailwind v4

#### Added
- **Komplett auf FastAPI umgestellt**: Der Flask-Webserver `llmWiki.py` (samt `editor.py`, `email_sender.py`) wurde vollständig entfernt. Alle Routen, Services und Template-Helfer wurden 1:1 nach FastAPI portiert; die bestehenden Jinja2-Templates werden weiterverwendet.
- **Mehrere Wikis (Multi-Wiki)**: Jedes Wiki liegt unter `wikis/<name>/` mit eigenem `index.md`/`log.md`. Das ursprüngliche `wiki/` wird beim ersten Start automatisch nach `wikis/main/` migriert.
- **Authentifizierung**: Login mit Benutzername + Passwort (Argon2-Hashes, signierte Sessions). Beim ersten Start wird über `/login` automatisch der erste Admin angelegt. Benutzer- und API-Key-Verwaltung unter `/users` bzw. `/api-keys` (nur Admin).
- **JSON-API** unter `/LLMWikiNG/api/v1` (Key-geschützt via `X-API-Key`, optional mit `X-API-Password`). Endpunkte für Wikis, Seiten, Suche, Graph, Stats, Lint, Status.
- **Theme nur in den Einstellungen**: Das Erscheinungsbild (Dark/Light) wird ausschließlich in `Einstellungen → Erscheinungsbild` geändert und persistent in `config.json` gespeichert (`"theme"`). Dark Mode ist Standard und wird server-seitig aus `config.json` geladen (keine FOUC, keine Toggle-Buttons in der Sidebar/Header).
- **Dokumentationsseite** `/docs` (Sidebar-Link, Übersicht zu Erste Schritte, Multi-Wiki, Auth, API, Frontend, Web-Routen).
- **Einstellungs-Tabs erweitert**: Die Settings-Seite enthält nun zusätzliche Tabs **Benutzerverwaltung** (`/users`) und **API-Schlüssel** (`/api-keys`) mit Anlegen/Löschen direkt in der WebUI. Das Dashboard zeigt Wiki-Anzahl und per-Wiki-Statistiken.

#### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- **Fehlende Übersetzungen in Einstellungen**: `users.*`- und `apikeys.*`-Schlüssel sowie `users.create_hint` ergänzt (DE/EN) – Tab-Inhalte renderten zuvor teils als Roh-Keys.
- **Theme-Persistenz**: Alle Einstellungen (Theme, Sprache, SMTP) werden ausschließlich in `config.json` gespeichert und server-seitig geladen; das Erscheinungsbild ist Dark-Standard, ohne Umschalter in der Sidebar.
- **Dashboard überarbeitet**: Zeigt nun Wiki-Anzahl, gesamt- und pro-Wiki-Statistiken (Seiten, Rohquellen, Exporte) sowie eine Wiki-Übersicht mit Direktlinks.
- **Einstellungen erweitert**: Benutzer- und API-Key-Verwaltung sind jetzt als Tabs (`Benutzer`, `API-Keys`) in den Einstellungen integriert (neue Raw-Key-Anzeige inklusive).
- **JSON-API paritätisch erweitert** (`/api/v1`): User- & API-Key-CRUD (Admin), Ingest-Upload/-Pending/-Process, Seiten-Export, `system/status` und `system/sync`.
- **API-Exception-Handling korrigiert**: HTTP-Fehler bei API-Anfragen (`/api/v1/...`) liefern nun korrekte JSON-Fehlermeldungen statt einer HTML-Seite.
- **API-Key Performance optimiert**: Aktualisierung des `last_used` Felds wird jetzt asynchron über FastAPI-BackgroundTasks abgewickelt, um I/O-Blockaden der API zu verhindern.

#### Changed
- **Frontend auf Tailwind CSS v4**: CSS-First-Pipeline (`@theme` mit oklch-Design-Tokens, Dark Mode, responsiv). Build via `frontend/` → `static/css/tailwind-build.css`.
- **JavaScript externalisiert**: Alle Inline-Skripte wurden in ES-Module ausgelagert (`static/js/`: app, navigation, auth, graph, editor, settings, presets, update, page, ingest). Nur der `window.BASE_PATH`-Schalter verbleibt inline.
- **Routen unter Basis-Pfad** `/LLMWikiNG` (konfigurierbar via `LLMWIKI_BASE_PATH`).
- **Konfiguration** zentral in `config.json` (Sprache, Theme, SMTP, `LLMWIKI_*`-Umgebungsvariablen für Secret/Basis-Pfad).

#### Removed
- Flask-Abhängigkeit und `llmWiki.py`/`editor.py`/`email_sender.py`.
- Theme-Toggle-Buttons aus Header und Sidebar (nur noch über Einstellungen).
- Redundante Artefakte: `frontend/static`, `frontend/templates`, `backend/scratch`, alte Scaffold-Reste, `tree.txt`, verwaistes `wiki/`.

---

## [1.8.0] – 2026-07-07

### Server-Reset, vollständige Dokumentation & Editor-Feature

#### Added
- **Server-Reset über `start.sh`**: Neuer `--reset`-Parameter für `start.sh` zum Zurücksetzen des Servers auf Werkseinstellungen. Löscht unwiderruflich alle Wiki-Seiten (`wiki/`), Rohquellen (`raw/`) und Exporte (`output_docs/`). Legt `index.md` und `log.md` OKF-konform neu an und setzt die qmd-Such-Collection zurück.
- **Non-interaktiver Reset**: `./start.sh --reset -y` bzw. `./start.sh --reset --yes` führt den Reset ohne manuelle Bestätigung aus.
- **Dokumentation vervollständigt (README & Über-Seite)**: Fehlende Features (Editor, Einstellungen) in den Feature-Listen ergänzt. `--reset` in Server-Parametern dokumentiert. CLI-Befehlsreferenz auf der Über-Seite komplettiert (init, list, status, config, update, version, reset mit start.sh).

#### Changed
- **Version auf 1.8.0 angehoben** (VERSION, wiki.sh)
- **start.sh-Banner**: Version wird nun dynamisch aus der `VERSION`-Datei gelesen

## [1.7.0] – 2026-07-07

### Editor-Bearbeitungs-Buttons & Universeller Editor

#### Added
- **Bearbeiten-Buttons**: Jede Wiki-Seite und jede Rohquelle hat jetzt einen „Bearbeiten“-Button, der die Seite direkt im Editor öffnet.
- **Universeller Editor**: Der Rohquellen-Editor wurde in einen allgemeinen Editor umbenannt (`editor.py` / `editor.html`) und unterstützt nun sowohl Wiki-Seiten (`wiki/`) als auch Rohquellen (`raw/`).
- **Ordner-Weiche**: Automatische Erkennung des Zielverzeichnisses basierend auf dem gewählten Modus.

## [1.6.0] – 2026-07-07

### Universeller Editor & Bearbeitungs-Buttons

#### Added
- **Universeller Editor** (`editor.py` / `editor.html`): Der Rohquellen-Editor wurde in einen allgemeinen, mächtigen „Editor“ umbenannt und erweitert.
- **Wiki-Seiten bearbeiten**: Jede Wiki-Seite hat jetzt einen „Bearbeiten“-Button erhalten, welcher die Seite direkt im Editor öffnet.
- **Rohquellen bearbeiten**: Jede Text-Rohquelle besitzt einen „Bearbeiten“-Button, um sie im Browser zu verändern, bevor sie eingespielt wird.
- **Ordner-Weiche**: Der Editor lädt und speichert Dokumente dynamisch im korrekten Verzeichnis (`wiki/` oder `raw/`), basierend auf dem Modus.
- **Aktualisierte Lokalisierung**: Alle Begriffe wurden von „Rohquellen-Editor“ auf „Editor“ vereinheitlicht und angepasst.

## [1.5.0] – 2026-07-07

### Erweiterter WYSIWYG Rohquellen-Editor

#### Added
- **Markdown-Formatierungen im WYSIWYG-Editor**: Unterstützung für Links (Prompt-Eingabe), Bilder (Prompt-Eingabe), Inline-Code (`<code>`), Blockquotes (`<blockquote>`), Trennlinien (`<hr>`) und Durchstreichen (`~~`).
- **Erweiterte Toolbar**: Neue interaktive Symbole und Buttons zur schnellen Formatierung.
- **Optimierte HTML-to-Markdown-Konvertierung**: Clientseitiges Scripting wurde erweitert, um all diese neuen Tags nativ in korrektes Markdown umzuwandeln.

## [1.4.0] – 2026-07-07

### Browser-basierter Rohquellen-Editor

#### Added
- **Browser-Editor Modul** (`raw_editor.py`): Ermöglicht das Verfassen und Bearbeiten von Dokumenten direkt im Browser.
- **Dual-Editor Design** (`raw_editor.html`): Umschaltbar zwischen einem ablenkungsfreien WYSIWYG-Modus (mit Echtzeit-Vorschau) und einem rohen Markdown-Editor.
- **Vanilla-JavaScript**: Absolut freie Implementierung ohne externe JS-Bibliotheken zur Einhaltung maximaler Performance und Ladezeiten.
- **Sidebar-Link**: Direkte Verlinkung über das Hauptmenü als „Rohquellen-Editor“.
- **Sprachunterstützung**: Lokalisierte Texte für den Editor in Deutsch und Englisch (`de.json`, `en.json`).

## [1.3.0] – 2026-07-07

### Open Knowledge Format (OKF) Support

#### Added
- **OKF-Unterstützung**: Vollständige Einhaltung der OKF v0.1 Spezifikation für Wiki-Seiten, Inhaltsverzeichnis (`index.md`) und Änderungslog (`log.md`).
- **Standard Markdown Links**: Interne Links werden als native Markdown-Links (`[Text](/slug.md)`) anstelle von Obsidian-Wikilinks (`[[Link]]`) gepflegt.
- **Hierarchische Konzepte**: Unterstützung von tiefen und strukturierten Ordnerhierarchien im Wiki.
- **Migrationswerkzeug** (`tools/migrate_to_okf.py`): Python-Skript zur automatischen Konvertierung bestehender Wikis.

#### Changed
- **Linter & Links**: CLI und Web-Linter prüfen nun rekursiv und erkennen standardmäßige Markdown-Links anstelle der alten Wikilinks.
- **Wissensgraph**: Der 2D-Wissensgraph extrahiert Verbindungen nun aus nativem Markdown.
- **System-Prompt**: `prompts/system.md` dahingehend aktualisiert, dass neue Seiten nur noch im OKF-Standard verfasst werden.

## [1.2.0] – 2026-07-06

### Git-basierte Update-Funktion

#### Changed
- **Update-Mechanismus**: Von curl+unzip auf Git umgestellt (`git fetch origin && git reset --hard origin/main`)
- **Versionsprüfung**: Nutzt jetzt `git fetch` + `git show origin/main:VERSION` statt curl
- **update.sh**: Komplett überarbeitet – prüft auf Git-Verfügbarkeit, erstellt Backup, stasht lokale Änderungen, führt `git reset --hard origin/main` aus

#### Removed
- Abhängigkeit von `curl` und `unzip` für Updates (weiterhin für andere Funktionen verfügbar)

---

## [1.1.0] – 2026-07-06

### Mehrsprachigkeit & Einstellungs-Seite

#### Added
- **Mehrsprachigkeit**: Vollständige Internationalisierung (DE/EN) mit Sprachumschaltung via Cookie (`?lang=de|en`)
- **Einstellungs-Seite** (`/settings`): Tab-basierte Oberfläche mit Sprache, SMTP-Konfiguration, Gesundheitscheck und Update
- **Sprach-Parameter** für Server-Start: `--lang/-l` (CLI), `"language"` in `config.json`
- **Drittanbieter-Credits**: vis-network Lizenzhinweise in README, about.html und graph.html
- **Übersetzung**: Alle 17 HTML-Templates nutzen `{{ _('key') }}`-Funktion, 435 Strings in `lang/de.json` und `lang/en.json`

#### Changed
- **Update-Funktion**: Von eigener Seite (`/admin/update`) in Einstellungs-Tab verschoben
- **Sidebar**: Aufgeräumt – Lint, Config und Update nur noch über Einstellungen erreichbar
- **README & about.html**: Vollständige Server-Parameter-Dokumentation

#### Removed
- Separate `/admin/update`-Seite (weitergeleitet zu `/settings?tab=update`)
- Separate `/lint`- und `/config`-Menüpunkte in der Sidebar
- Sprachwechsler aus der Sidebar (jetzt in Einstellungen)

---

## [1.0.0] – 2026-07-06

### Erster stabiler Release

Dies ist der erste vollständige Release von LLMWikiNG – einer persönlichen
Wissensdatenbank, die mittels lokaler LLMs und des Karpathy-Wiki-Patterns
betrieben wird.

#### Highlights

- **CLI-Tool (`wiki.sh`)** mit init, ingest, search, export, lint, sync,
  reindex, list, status, config – alles über ein einziges Shell-Skript
- **Web-Interface (`llmWiki.py`)** mit Flask/Uvicorn im Tokyo-Night-Design
- **Interaktiver Wissensgraph** via vis-network.js (offline, farbcodiert)
- **Wochenberichte & E-Mail-Briefings** mit SMTP-Presets für Gmail,
  ProtonMail Bridge und Mail.ru
- **BM25-Volltextsuche** mit Term-Highlighting in Wiki, Rohquellen und Exporten
- **Web-Linter** für verwaiste Seiten, Staleness, defekte Quellen-Referenzen
- **Web-Ingest** mit Upload, Text-Paste und URL-Merkzettel

#### Features im Detail

- init: Ordnerstruktur, index.md, log.md, qmd-Collection
- ingest: Quelle nach raw/ archivieren, Wiki-Seite mit YAML-Frontmatter,
  LLM-Zusammenfassung, index+log update, qmd sync
- search: Hybrid-Suche (BM25 + Vektor) via qmd, JSON-Ausgabe
- lint: Orphan-Seiten, fehlende Links, fehlende Seiten, Statistiken
- export: Wiki-Seite nach output_docs/ kopieren
- list: Alle Wiki-Dokumente anzeigen
- reindex: index.md neu aufbauen
- status: Wiki-Statistiken + Tool-Verfügbarkeit
- config: Aktuelle Konfiguration anzeigen
- Dashboard (/), Wiki-Ansicht (/wiki/&lt;page&gt;), Suche (/search),
  Web-Ingest (/ingest), Wissensgraph (/graph), Linter (/lint),
  Status (/status), Briefings (/briefings), SMTP-Config (/config),
  Rohquellen (/raw), Exporte (/export)

#### Technik

- LLM-Backends: ollama (Standard), agy, opencode
- Suchmaschine: qmd (BM25 + Vektor)
- Webserver: Flask + Uvicorn (ASGI)
- Templates: Jinja2 mit Tokyo-Night Dark Theme
- Lizenz: Unlicense (Public Domain)

---

## [0.1.0] – 2026-07-06

### Initialer Commit

Erste Version des Projekts mit grundlegender Struktur:
- README.md, Lizenz, Git-Ignore
- .agy.yaml mit Agenten-Konfiguration
- wiki.sh (CLI) und llmWiki.py (Web-Interface)
- prompts/system.md (erster System-Prompt)
- Templates, Styles, Wiki-Seiten
- start.sh, email_sender.py
- tools/: qmd_search.sh, read_and_export.sh

---

## Template

<!--
  Format für neue Einträge:

## [VERSION] – YYYY-MM-DD

### Added
- ...

### Changed
- ...

### Deprecated
- ...

### Removed
- ...

### Added
- Added `summarize_okf_compliance()` in `backend/services/okf.py` to inspect OKF v0.3 metadata and producer extensions without mutating documents.

### Fixed
- Bounded `okf_search` (query <= 1000 chars, limit <= 200), `okf_list_pages` (limit <= 500, offset >= 0), and `okf_audit_logs` (limit 1–100, offset >= 0) in `backend/api/routes/mcp.py`.
- ...

### Security
- ...
-->
