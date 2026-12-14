# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Regression tests for local knowledge quality controls."""


def test_source_change_is_detected_and_usage_is_aggregated(tmp_path, monkeypatch):
    import services.quality as quality

    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    source = raw_dir / "article.md"
    source.write_text("first revision", encoding="utf-8")
    monkeypatch.setattr(quality, "RAW_DIR", raw_dir)
    monkeypatch.setattr(quality, "_USAGE_FILE", tmp_path / "usage.json")

    stamped = quality.stamp_source_fingerprints(
        "---\ntype: Reference\ntitle: Article\n---\n**Quelle:** `article.md`\n"
    )
    assert "source_fingerprints:" in stamped
    assert quality.stale_sources(stamped) == []

    source.write_text("second revision", encoding="utf-8")
    assert quality.stale_sources(stamped)[0]["source"] == "article.md"

    quality.record_usage("main", "article", "api")
    quality.record_usage("main", "article", "mcp")
    assert quality.usage_summary("main")["total_reads"] == 2


def test_usage_counter_is_atomic_for_concurrent_writes(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import services.quality as quality

    monkeypatch.setattr(quality, "_USAGE_FILE", tmp_path / "usage.json")
    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(lambda _: quality.record_usage("main", "page", "api"), range(48)))
    assert quality.usage_summary("main")["total_reads"] == 48
    assert quality.usage_summary("main")["channels"]["api"] == 48


def test_duplicate_page_detection(tmp_project):
    from core.config import wiki_path
    from services.quality import find_similar_pages

    root = wiki_path("main")
    (root / "existing.md").write_text(
        "---\ntype: Concept\ntitle: Search Index\n---\n# Search Index\n\nMatrix search index stores documents.",
        encoding="utf-8",
    )
    matches = find_similar_pages("main", "Search Index", "Matrix search index stores documents.")
    assert matches and matches[0]["slug"] == "existing"


def test_similarity_token_cache_invalidates_on_edit_and_skips_removed_file(tmp_project):
    from core.config import wiki_path
    from services.quality import find_similar_pages

    page = wiki_path("main") / "cached.md"
    page.write_text("---\ntype: Concept\ntitle: Unrelated subject\n---\nA unique unrelated body.", encoding="utf-8")
    first = find_similar_pages("main", "Unrelated subject", "A unique unrelated body.")
    assert first and first[0]["slug"] == "cached"

    page.write_text("---\ntype: Concept\ntitle: Completely changed\n---\nDifferent content entirely.", encoding="utf-8")
    page.touch()
    second = find_similar_pages("main", "Unrelated subject", "A unique unrelated body.")
    assert not second

    page.unlink()
    assert not find_similar_pages("main", "Unrelated subject", "A unique unrelated body.")


def test_parallel_similarity_scan_matches_serial_results_and_survives_concurrent_calls(tmp_project, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from core.config import wiki_path
    import services.quality as quality

    root = wiki_path("main")
    body = "shared alpha beta gamma delta epsilon zeta eta theta iota kappa lambda"
    for index in range(520):
        (root / f"candidate-{index:04}.md").write_text(
            f"---\ntype: Concept\ntitle: Shared Candidate {index}\n---\n{body} unique{index}",
            encoding="utf-8",
        )

    query = ("Shared Candidate", body)
    monkeypatch.setattr(quality, "_SIMILARITY_PARALLEL_THRESHOLD", 10_000)
    expected = quality.find_similar_pages("main", *query)

    monkeypatch.setattr(quality, "_SIMILARITY_PARALLEL_THRESHOLD", 16)
    with quality._SIMILARITY_CACHE_LOCK:
        quality._SIMILARITY_CACHE.clear()
        quality._SIMILARITY_CACHE_BYTES = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: quality.find_similar_pages("main", *query), range(8)))
    assert results == [expected] * 8
    with quality._SIMILARITY_CACHE_LOCK:
        cached_weight = sum(entry[5] for entry in quality._SIMILARITY_CACHE.values())
        assert quality._SIMILARITY_CACHE_BYTES == cached_weight
        assert quality._SIMILARITY_CACHE_BYTES <= quality._SIMILARITY_CACHE_MAX_BYTES
