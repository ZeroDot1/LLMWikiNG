# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compare serial and bounded parallel duplicate-page scans on CPython 3.15t."""

from __future__ import annotations

import argparse
import statistics
import sys
import sysconfig
import tempfile
import time
from pathlib import Path

import core.config as config
import services.quality as quality


def _clear_similarity_cache() -> None:
    with quality._SIMILARITY_CACHE_LOCK:
        quality._SIMILARITY_CACHE.clear()
        quality._SIMILARITY_CACHE_BYTES = 0


def _make_fixture(root: Path, page_count: int) -> str:
    root.mkdir(parents=True)
    words = [f"term{index}" for index in range(500)]
    for index in range(page_count):
        start = (index * 13) % 400
        body = " ".join(words[start : start + 100] + [f"page{index}", f"category{index % 15}"])
        (root / f"page-{index:05}.md").write_text(
            f"---\ntype: Concept\ntitle: Topic {index}\n---\n{body}", encoding="utf-8",
        )
    return " ".join(words[:140])


def _run(wiki: str, query: str, mode: str) -> list[dict[str, object]]:
    if mode == "adaptive":
        return quality.find_similar_pages(wiki, "Topic query", query)

    incoming = quality._tokens("Topic query\n" + query)
    matches = []
    root = config.wiki_path(wiki, create=False)
    for page in root.glob("*.md"):
        if page.stem in {"index", "log", "ingestlater", ""}:
            continue
        try:
            existing_title, existing = quality._page_similarity_tokens(page)
        except OSError:
            continue
        union = incoming | existing
        score = len(incoming & existing) / len(union) if union else 0.0
        if score >= 0.72:
            matches.append({"slug": page.stem, "title": existing_title, "similarity": round(score, 3)})
    return sorted(matches, key=lambda item: float(item["similarity"]), reverse=True)[:5]


def _measure(wiki: str, query: str, mode: str, repeats: int, cold: bool) -> list[float]:
    samples = []
    for _ in range(repeats):
        if cold:
            _clear_similarity_cache()
        started = time.perf_counter()
        _run(wiki, query, mode)
        samples.append((time.perf_counter() - started) * 1000)
    return samples


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[1500, 5000])
    parser.add_argument("--cold-repeats", type=int, default=5)
    parser.add_argument("--warm-repeats", type=int, default=9)
    args = parser.parse_args()

    if sysconfig.get_config_var("Py_GIL_DISABLED") != 1 or sys._is_gil_enabled():
        raise SystemExit("Run this benchmark using a GIL-disabled free-threaded CPython build.")

    for page_count in args.sizes:
        with tempfile.TemporaryDirectory(prefix="llmwiking-similarity-benchmark-") as temp_dir:
            wiki_root = Path(temp_dir) / "wikis" / "main"
            config.WIKIS_ROOT = Path(temp_dir) / "wikis"
            query = _make_fixture(wiki_root, page_count)
            _clear_similarity_cache()
            serial_result = _run("main", query, "serial")
            _clear_similarity_cache()
            parallel_result = _run("main", query, "adaptive")
            if serial_result != parallel_result:
                raise AssertionError(f"serial/parallel results differ for {page_count} pages")

            for phase, repeats, cold in (
                ("cold", args.cold_repeats, True),
                ("warm", args.warm_repeats, False),
            ):
                for mode in ("serial", "adaptive"):
                    _clear_similarity_cache()
                    _run("main", query, mode)  # populate a warm cache for this path
                    samples = _measure("main", query, mode, repeats, cold)
                    print(
                        f"pages={page_count} phase={phase} mode={mode} "
                        f"samples_ms={','.join(f'{sample:.2f}' for sample in samples)} "
                        f"median_ms={statistics.median(samples):.2f}",
                        flush=True,
                    )


if __name__ == "__main__":
    main()
