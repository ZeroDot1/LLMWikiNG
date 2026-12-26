# Migrating Python applications to free-threaded CPython

This guide is a practical migration playbook. Free-threaded mode removes the
global interpreter lock (GIL) from a specially built CPython runtime; it does
not make arbitrary applications thread-safe or guarantee that every workload
gets faster. Apply the steps incrementally and measure the actual application.

## 1. Select and verify a runtime

Use a free-threaded interpreter build, commonly identified by a `t` executable
such as `python3.13t` or `python3.15t`. Check both the build and runtime state:

```python
import sys
import sysconfig

assert sysconfig.get_config_var("Py_GIL_DISABLED") == 1
assert hasattr(sys, "_is_gil_enabled")
assert not sys._is_gil_enabled()
print(sys.version, sys.executable)
```

Import application dependencies before the second runtime-state check. A
native extension without free-threading support can enable the GIL again:

```python
import sys
import sysconfig

assert sysconfig.get_config_var("Py_GIL_DISABLED") == 1
import your_application  # import all production modules/dependencies
assert not sys._is_gil_enabled(), "an import re-enabled the GIL"
```

Pin the interpreter in Docker, virtualenv creation, local launchers, CI and
service units. Fail startup if the expected runtime is absent; do not silently
fall back to the regular GIL build. Put the virtualenv first on `PATH` when
unqualified `python` commands are expected inside a container. Verify the
same command users will run, for example:

```sh
docker run --rm myapp:latest python -c \
  'import sys,sysconfig; print(sys.executable,sysconfig.get_config_var("Py_GIL_DISABLED"),sys._is_gil_enabled())'
```

## 2. Audit shared mutable state

Search for module globals, singleton services, caches, registries, counters,
lazy initialization, and shared files. Built-in containers protect their own
internal integrity; that does not make a multi-step application operation
atomic. Lock the whole invariant, use a per-key lock where useful, or publish
immutable snapshots.

Unsafe check-then-act:

```python
if key not in cache:
    cache[key] = load_value(key)
```

Serialized cache fill:

```python
from threading import RLock

_cache_lock = RLock()
_cache = {}

def get_value(key):
    with _cache_lock:
        if key not in _cache:
            _cache[key] = load_value(key)
        return _cache[key]
```

For slow loads, avoid holding one global lock throughout I/O. Use a per-key
lock or a single-flight `Future` map so unrelated keys can proceed while
concurrent requests for the same key share one load. Bound and expire caches;
protect eviction and publication with the same synchronization discipline.

Read-modify-write updates must also be one transaction:

```python
with user_store_lock:
    users = read_users()
    validate_change(users, update)
    write_users_atomically(users)
```

An atomic rename prevents readers from seeing a partial file, but does not
prevent lost updates between separate read and write operations. Use a lock
covering both operations. For multiple processes or hosts, use a database
transaction or an inter-process lock; `threading.Lock` only coordinates threads
inside one process.

## 3. Treat filesystem paths as shared state

Use a stable lock identity for each canonical target path. Protect compound
operations such as existence-check plus create, read-modify-write, rename,
delete, sidecar generation, and index updates with the same path or domain
lock. Keep a consistent lock order and never wait for unrelated I/O while
holding a broad global lock.

```python
from pathlib import Path
from core.file_locks import lock_path

target = Path(path).resolve()
with lock_path(target):
    current = target.read_text(encoding="utf-8") if target.exists() else ""
    updated = transform(current)
    write_temp_and_replace(target, updated)  # temp file in target directory
```

Atomic replacement protects file integrity; the surrounding lock protects the
read/modify/write invariant. If other processes can write the same file, use
cross-process coordination too.

## 4. Separate async I/O from CPU parallelism

`asyncio` makes waiting on network and async file/database APIs cooperative.
It does not make synchronous filesystem, template, compression, or CPU work
non-blocking. Offload blocking work from an event loop to a bounded executor.
Keep the executor bounded to provide backpressure:

```python
import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial

workers = ThreadPoolExecutor(max_workers=8, thread_name_prefix="app-worker")

async def run_blocking(func, /, *args, **kwargs):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(workers, partial(func, *args, **kwargs))

async def endpoint():
    return await asyncio.gather(
        run_blocking(read_independent_metadata),
        run_blocking(read_independent_settings),
    )
```

Do not pass a shared mutable object to concurrent tasks unless ownership or
locking is explicit. `asyncio.gather` is appropriate for independent work;
preserve ordering and define cancellation/error behavior where tasks can fail.

For CPU-heavy pure-Python work, threads can execute in parallel when the GIL
is disabled. Partition independent inputs, bound worker count, and combine
results deterministically:

```python
from concurrent.futures import ThreadPoolExecutor

def score_batch(batch, immutable_snapshot):
    return [score(item, immutable_snapshot) for item in batch]

with ThreadPoolExecutor(max_workers=4) as pool:
    futures = [pool.submit(score_batch, batch, snapshot) for batch in batches]
    scores = [score for future in futures for score in future.result()]
```

Benchmark serial and threaded versions with the same warmed inputs and output
checks. Small tasks, lock contention, memory bandwidth, or I/O saturation can
make threads slower. Avoid creating an unbounded executor per request.

## 5. Audit native extensions

Inventory packages with native code (including transitive dependencies).
Upgrade to versions that explicitly support free-threaded CPython and install
compatible wheels. Import the full production stack in CI and assert the GIL
remains disabled. For extension authors, audit every C-level shared global,
reference-count assumption, borrowed reference, mutable object access, and
callback. Only declare the extension GIL-independent after that audit; use the
documented module slot for the targeted CPython version. A declaration is a
promise of thread safety, not a way to turn it on.

## 6. Test races and behavior

- Run unit and integration suites on the free-threaded build, not only on a
  conventional interpreter.
- Add barrier-driven tests for concurrent cache misses, updates to the same
  record, create/delete races, counter updates, and simultaneous startup.
- Assert invariants and final data, not merely absence of exceptions.
- Repeatedly run the suite and stress selected operations with more workers
  than CPU cores; use timeouts to expose deadlocks.
- Recheck `sys._is_gil_enabled()` after test collection and after imports.
- Use race-oriented tools and native-extension sanitizers when maintaining C
  extensions.

## 7. Roll out and measure

Capture a GIL-enabled baseline and a free-threaded result with the same Python
version where possible, workload, input size, machine, worker count, warm-up,
and repetition count. Report median and tail latency, throughput, memory, CPU,
errors, and lock contention. Keep negative measurements. Do not infer production
or large-corpus capacity from a synthetic microbenchmark.

Deploy behind a reversible image/tag or canary. Monitor latency, memory,
thread count, failures and GIL state; retain an explicit rollback runtime while
the rollout is being evaluated. Rebuild and recreate containers when the image
or runtime dependencies change.

## LLMWikiNG container example

The repository Dockerfile installs `3.15.2+freethreaded`. Its image build
imports the application route modules and fails unless `Py_GIL_DISABLED == 1`
and the GIL stays disabled. The entrypoint repeats the runtime check before
starting daemons, and the virtualenv is first on `PATH`; application startup
also checks the runtime. In the verified local container, `python` resolved to
`/opt/llmwiking-venv/bin/python`, reported `Py_GIL_DISABLED=1`, and
`sys._is_gil_enabled() == False`. This confirms that image and startup path; it
does not guarantee that every workload is faster or establish production/NAS
performance.

## Sources and related project records

- Python documentation concept: `python-docs/python-free-threading-pep703-guide`.
- LLMWikiNG audit: `dev/python-315-free-threading-final-audit-2026-12-10`.
- LLMWikiNG container/startup verification: `dev/startup-update-container-restart-verification-2026-12-10`.
- Project-specific shared-state review: `dev/free-threaded-application-completeness-audit-2026-12-10`.

## v3.3.2.0 Async & Free-Threading Additions

- `run_bounded_parallel()` (`backend/services/async_utils.py`) uses `anyio.CapacityLimiter` to parallelize CPU/I/O work across worker threads without overloading the ASGI event loop.
- `api_system_health` (`backend/api/routes/api.py`), `matrix_ingest_bulk`, and `_rebuild_index_async` (`backend/api/routes/matrix.py`) offload and parallelize per-wiki/per-document work across free-threaded workers.
- `okf_system_status`, `okf_system_sync`, `okf_create_wiki`, and `okf_delete_wiki` (`backend/api/routes/mcp.py`) run as native `async def` coroutines with `asyncio.gather` / `run_blocking`.
- `tests/test_mcp_api_async.py` verifies `sys._is_gil_enabled() is False`, `run_bounded_parallel()` ordering, and native `async` MCP tool signatures.
- Adaptive worker-pool scaling (`os.cpu_count()`, up to 24 workers in `async_utils.py`, `quality.py`, `status.py`, `matrix.py`, and up to 16 in `mcp.py`) is verified by `tests/test_adaptive_scaling.py`.
