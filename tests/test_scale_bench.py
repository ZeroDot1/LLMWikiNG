"""Tests for reproducible async & free-threaded scale benchmark (Issue #6)."""

import sys

import pytest


@pytest.mark.asyncio
async def test_scale_benchmark_smoke_under_no_gil():
    from benchmarks.scale_bench import format_markdown_report, run_scale_benchmark

    assert sys._is_gil_enabled() is False
    report = await run_scale_benchmark(sizes=[40], queries=5, concurrency=4, seed=42)
    assert report["scope"] == "synthetic_local_benchmark"
    assert report["gil_enabled"] is False
    assert len(report["results"]) == 1
    row = report["results"][0]
    assert row["pages"] == 40
    assert row["docs_per_sec"] > 0
    assert row["all_conc_p50_ms"] >= 0
    assert row["cache_entries"] > 0
    assert row["graph_search_ms"] >= 0
    assert row["peak_rss_mb"] > 0
    md = format_markdown_report(report)
    assert "| 40 |" in md
