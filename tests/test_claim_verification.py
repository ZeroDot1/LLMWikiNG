"""Tests for deterministic quote-grounding, unclear-exit, and date checks (Issue #5)."""

import asyncio
import sys
from pathlib import Path

import pytest


def test_unclear_verdict_and_low_confidence_flag_review():
    from services.claim_verification import evaluate_claim_spot_check

    assert sys._is_gil_enabled() is False
    res_unclear = evaluate_claim_spot_check(verdict="unclear", confidence=0.95)
    assert res_unclear["needs_review"] is True
    assert "unclear_verdict" in res_unclear["review_reasons"]

    res_low = evaluate_claim_spot_check(verdict="supported", confidence=0.65)
    assert res_low["needs_review"] is True
    assert any(r.startswith("low_confidence:") for r in res_low["review_reasons"])


def test_quote_grounding_against_raw_file(tmp_path: Path):
    from services.claim_verification import evaluate_claim_spot_check

    raw_file = tmp_path / "source.txt"
    raw_file.write_text("LLMWikiNG stores concepts as Markdown with YAML frontmatter.", encoding="utf-8")

    ok = evaluate_claim_spot_check(
        verdict="supported",
        confidence=0.92,
        quote="stores concepts as markdown with yaml frontmatter",
        raw_paths=[raw_file],
        claim_date="2026-12-01",
    )
    assert ok["quote_grounded"] is True
    assert ok["needs_review"] is False

    hallucinated = evaluate_claim_spot_check(
        verdict="supported",
        confidence=0.92,
        quote="this quote does not exist in raw",
        raw_paths=[raw_file],
    )
    assert hallucinated["quote_grounded"] is False
    assert hallucinated["needs_review"] is True
    assert "quote_not_found_in_raw" in hallucinated["review_reasons"]


def test_date_validation_flags_invalid_and_future():
    from services.claim_verification import validate_claim_date

    assert validate_claim_date("")["status"] == "missing"
    assert validate_claim_date("not-a-date")["status"] == "invalid"
    assert validate_claim_date("2099-01-01")["status"] == "future"
    assert validate_claim_date("2026-01-15")["valid"] is True


@pytest.mark.asyncio
async def test_evaluate_claim_spot_check_async_concurrent(tmp_path: Path):
    from services.claim_verification import evaluate_claim_spot_check_async

    raw_file = tmp_path / "doc.md"
    raw_file.write_text("Deterministic verification works concurrently.", encoding="utf-8")
    r1, r2 = await asyncio.gather(
        evaluate_claim_spot_check_async(verdict="supported", confidence=0.9, quote="works concurrently", raw_paths=[raw_file]),
        evaluate_claim_spot_check_async(verdict="unclear"),
    )
    assert r1["quote_grounded"] is True
    assert r2["needs_review"] is True


def test_spot_check_persists_verification_fields_via_rest_api(client, sample_api_keys, tmp_project):
    from services.source_spot_checks import _connect, get_weekly_claim_sample

    # Insert a minimal weekly batch & item to test REST API + SQLite persistence
    conn = _connect()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO claim_spot_batches(batch_id,week,state,seed,eligible_count,created_at,updated_at) "
            "VALUES('b1','2026-W52','ready','42',1,'2026-12-26T00:00:00Z','2026-12-26T00:00:00Z')"
        )
        conn.execute(
            "INSERT OR IGNORE INTO claim_spot_items(item_id,batch_id,wiki,slug,title,sources_json,existing_reviews_json) "
            "VALUES('item-1','b1','main','page-a','Page A','[{\"id\":\"s1\",\"resource\":\"raw/main/a.txt\"}]','[]')"
        )
        conn.commit()
    finally:
        conn.close()

    headers = {"X-API-Key": sample_api_keys[1]["raw_key"]}
    resp = client.post(
        "/LLMWikiNG/api/v1/sources/spot-checks/item-1/result",
        headers=headers,
        json={
            "outcome": "supported",
            "claim_locator": "Section 1",
            "verdict": "unclear",
            "confidence": 0.72,
            "claim_date": "2099-01-01",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["verification"]["needs_review"] is True
    assert "unclear_verdict" in data["verification"]["review_reasons"]
    assert "date_future" in data["verification"]["review_reasons"]

    sample = get_weekly_claim_sample("2026-W52")
    persisted = next(i for i in sample["items"] if i["item_id"] == "item-1")
    assert persisted["verdict"] == "unclear"
    assert persisted["needs_review"] == 1
    assert persisted["date_status"] == "future"
