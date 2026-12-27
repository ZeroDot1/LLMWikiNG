# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reproducible async & free-threaded scale benchmark for Matrix FTS5, WikiCache, and Graph (Issue #6)."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import resource
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def _peak_rss_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)


def _build_synthetic_doc(idx: int, total: int, rng: random.Random) -> dict:
    wiki_id = "bench_a" if idx % 2 == 0 else "bench_b"
    slug = f"concept-{idx:05d}"
    links = [f"[[concept-{rng.randrange(total):05d}]]" for _ in range(3)]
    topics = ["matrix", "okf", "magma", "async", "freethreading", "fts5"]
    tag = topics[idx % len(topics)]
    body = (
        f"---\ntitle: Concept {idx}\ntype: concept\ntags: [{tag}, benchmark]\n---\n"
        f"# Concept {idx}\n\n"
        f"Synthetic OKF v0.3 benchmark note covering {tag} indexing and {' '.join(links)}.\n"
    )
    return {"wiki_id": wiki_id, "doc_id": slug, "title": f"Concept {idx}", "content": body, "tags": [tag, "benchmark"], "links": links}


async def _benchmark_size(size: int, *, queries: int, concurrency: int, seed: int) -> dict:
    from services.async_utils import run_bounded_parallel
    from services.cache import WikiCache
    from services.lint import compute_graph_connectivity
    from services.matrix_indexer import MatrixIndexer
    from services.matrix_searcher import MatrixSearcher

    rng = random.Random(seed + size)
    docs = await run_bounded_parallel(lambda i: _build_synthetic_doc(i, size, rng), list(range(size)))

    with tempfile.TemporaryDirectory(prefix="llmwiking_bench_") as tmp:
        data_root = Path(tmp) / "matrix"
        indexer = MatrixIndexer(data_root=data_root)
        await indexer.start()
        t0 = time.perf_counter()
        try:
            for d in docs:
                await indexer.index_document_async(
                    wiki_id=d["wiki_id"],
                    doc_id=d["doc_id"],
                    title=d["title"],
                    content=d["content"],
                    tags=d["tags"],
                )
            await indexer._write_queue.join()
        finally:
            await indexer.stop()
        index_sec = max(0.001, time.perf_counter() - t0)

        searcher = MatrixSearcher(data_root=data_root)
        terms = ["matrix", "okf", "magma", "async", "freethreading", "fts5"]

        async def _run_queries(wiki_ids: list[str]) -> tuple[list[float], list[float]]:
            async def _one(q_idx: int) -> float:
                q = terms[q_idx % len(terms)]
                qs = time.perf_counter()
                await searcher.search(wiki_ids, q, limit=20)
                return (time.perf_counter() - qs) * 1000.0

            seq = [await _one(i) for i in range(queries)]
            sem = asyncio.Semaphore(max(1, concurrency))

            async def _conc(q_idx: int) -> float:
                async with sem:
                    return await _one(q_idx)

            conc = list(await asyncio.gather(*(_conc(i) for i in range(queries))))
            return seq, conc

        seq_single, conc_single = await _run_queries(["bench_a"])
        seq_all, conc_all = await _run_queries(["bench_a", "bench_b"])

        # Exercise bounded LRU WikiCache
        cache = WikiCache(max_entries=256)
        for d in docs[: min(len(docs), 300)]:
            cache.set(f"{d['wiki_id']}:{d['doc_id']}", d["content"], None)
        for d in docs[: min(len(docs), 150)]:
            cache.get(f"{d['wiki_id']}:{d['doc_id']}", None)
        cache_stats = cache.stats()

        # Graph connectivity + paginated slice + node search
        slugs = {d["doc_id"] for d in docs}
        edges = [(d["doc_id"], link.strip("[]")) for d in docs for link in d["links"]]
        gt0 = time.perf_counter()
        conn = compute_graph_connectivity(slugs, edges)
        paginated_payload = json.dumps({"nodes": sorted(slugs)[:100], "connectivity": conn}).encode("utf-8")
        graph_page_ms = round((time.perf_counter() - gt0) * 1000.0, 2)

        st0 = time.perf_counter()
        _ = [s for s in slugs if "0001" in s]
        graph_search_ms = round((time.perf_counter() - st0) * 1000.0, 2)

        return {
            "pages": size,
            "index_sec": round(index_sec, 3),
            "docs_per_sec": round(size / index_sec, 1),
            "single_seq_p50_ms": _percentile(seq_single, 50),
            "single_conc_p50_ms": _percentile(conc_single, 50),
            "single_conc_p95_ms": _percentile(conc_single, 95),
            "all_conc_p50_ms": _percentile(conc_all, 50),
            "all_conc_p95_ms": _percentile(conc_all, 95),
            "all_conc_p99_ms": _percentile(conc_all, 99),
            "cache_entries": cache_stats.get("entries", 0),
            "graph_page_ms": graph_page_ms,
            "graph_search_ms": graph_search_ms,
            "graph_page_bytes": len(paginated_payload),
            "peak_rss_mb": _peak_rss_mb(),
        }


async def run_scale_benchmark(*, sizes: list[int], queries: int, concurrency: int, seed: int) -> dict:
    results = [
        await _benchmark_size(s, queries=queries, concurrency=concurrency, seed=seed)
        for s in sizes
    ]
    return {
        "scope": "synthetic_local_benchmark",
        "python_version": sys.version.split()[0],
        "gil_enabled": sys._is_gil_enabled() if hasattr(sys, "_is_gil_enabled") else True,
        "cpu_count": os.cpu_count() or 1,
        "seed": seed,
        "queries": queries,
        "concurrency": concurrency,
        "results": results,
    }


def format_markdown_report(report: dict) -> str:
    lines = [
        f"### LLMWikiNG Scale Benchmark (`{report['scope']}`, Python {report['python_version']}, GIL={report['gil_enabled']})\n",
        "| Pages | Index (s) | Docs/s | Single Conc p50/p95 (ms) | All-Wiki Conc p50/p95/p99 (ms) | Graph/Search (ms) | Peak RSS (MB) |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in report["results"]:
        lines.append(
            f"| {r['pages']} | {r['index_sec']} | {r['docs_per_sec']} | "
            f"{r['single_conc_p50_ms']}/{r['single_conc_p95_ms']} | "
            f"{r['all_conc_p50_ms']}/{r['all_conc_p95_ms']}/{r['all_conc_p99_ms']} | "
            f"{r['graph_page_ms']}/{r['graph_search_ms']} | {r['peak_rss_mb']} |"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Reproducible LLMWikiNG scale benchmark")
    parser.add_argument("--sizes", default="1000,5000", help="Comma-separated corpus sizes")
    parser.add_argument("--queries", type=int, default=25, help="Queries per mode")
    parser.add_argument("--concurrency", type=int, default=min(16, max(4, os.cpu_count() or 4)))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--json-out", default="", help="Optional path to write JSON report")
    args = parser.parse_args()

    sizes = [int(x.strip()) for x in args.sizes.split(",") if x.strip()]
    report = asyncio.run(
        run_scale_benchmark(sizes=sizes, queries=args.queries, concurrency=args.concurrency, seed=args.seed)
    )
    print(format_markdown_report(report))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
