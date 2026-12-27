# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Durable weekly sample queue for human claim-to-source spot checks."""

from __future__ import annotations

import json
import random
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote
from uuid import uuid4


OUTCOMES = {
    "supported",
    "mismatch_already_flagged",
    "mismatch_unflagged",
    "inconclusive",
}


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def current_week() -> str:
    return datetime.now(UTC).strftime("%G-W%V")


def _db_path() -> Path:
    from core.config import DATA_DIR
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR / "source_spot_checks.sqlite3"


def _connect() -> sqlite3.Connection:
    path = _db_path()
    database_existed = path.exists()
    connection = sqlite3.connect(path, timeout=20)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=20000")
        if not database_existed:
            connection.execute("PRAGMA journal_mode=WAL")
        tables_ready = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name IN ('claim_spot_batches','claim_spot_items')"
            )
        }
        if len(tables_ready) < 2:
            connection.executescript(
                """
        CREATE TABLE IF NOT EXISTS claim_spot_batches (
            batch_id TEXT PRIMARY KEY,
            week TEXT NOT NULL UNIQUE,
            state TEXT NOT NULL,
            seed TEXT NOT NULL,
            eligible_count INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            error TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS claim_spot_items (
            item_id TEXT PRIMARY KEY,
            batch_id TEXT NOT NULL REFERENCES claim_spot_batches(batch_id) ON DELETE CASCADE,
            wiki TEXT NOT NULL,
            slug TEXT NOT NULL,
            title TEXT NOT NULL,
            sources_json TEXT NOT NULL,
            existing_reviews_json TEXT NOT NULL,
            outcome TEXT,
            claim_locator TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            existing_review_id TEXT NOT NULL DEFAULT '',
            new_review_id TEXT NOT NULL DEFAULT '',
            reviewed_by TEXT NOT NULL DEFAULT '',
            reviewed_at TEXT NOT NULL DEFAULT '',
            UNIQUE(batch_id, wiki, slug)
        );
        CREATE INDEX IF NOT EXISTS idx_claim_spot_items_batch
            ON claim_spot_items(batch_id, wiki, slug);
                """
            )
        existing_cols = {
            row["name"] for row in connection.execute("PRAGMA table_info(claim_spot_items)").fetchall()
        }
        migrations = {
            "verdict": "TEXT NOT NULL DEFAULT ''",
            "confidence": "REAL",
            "quote": "TEXT NOT NULL DEFAULT ''",
            "quote_grounded": "INTEGER",
            "claim_date": "TEXT NOT NULL DEFAULT ''",
            "date_status": "TEXT NOT NULL DEFAULT ''",
            "needs_review": "INTEGER NOT NULL DEFAULT 0",
            "review_reasons_json": "TEXT NOT NULL DEFAULT '[]'",
        }
        for col_name, col_def in migrations.items():
            if col_name not in existing_cols:
                connection.execute(f"ALTER TABLE claim_spot_items ADD COLUMN {col_name} {col_def}")
    except BaseException:
        connection.close()
        raise
    return connection


def _read_sources_and_reviews(metadata: dict) -> tuple[list[dict], list[dict]]:
    from services.sources import normalize_sources

    try:
        raw_sources = metadata.get("sources")
        if not raw_sources and metadata.get("resource"):
            raw_sources = [{"resource": metadata["resource"], "title": metadata.get("title", "Source")}]
        sources = normalize_sources(raw_sources)
    except ValueError:
        return [], []
    reviews = metadata.get("source_reviews")
    if not isinstance(reviews, list):
        reviews = []
    source_ids = {
        str(source.get("id") or source["resource"])
        for source in sources
    }
    relevant = []
    for review in reviews:
        if not isinstance(review, dict):
            continue
        review_sources = review.get("source_ids") or []
        if isinstance(review_sources, str):
            review_sources = [review_sources]
        if source_ids.intersection(str(value) for value in review_sources):
            relevant.append({
                "id": str(review.get("id") or ""),
                "status": str(review.get("status") or ""),
                "claim": str(review.get("claim") or ""),
                "source_ids": [str(value) for value in review_sources],
            })
    return sources, relevant


def _archived_sources(sources: list[dict]) -> list[dict]:
    from core.config import RAW_DIR

    raw_root = RAW_DIR.resolve()
    archived = []
    for source in sources:
        resource = str(source.get("resource") or "")
        if not resource.startswith("/raw/"):
            continue
        relative = unquote(resource[len("/raw/"):])
        parts = Path(relative).parts
        if not parts or any(part in {"", ".", ".."} for part in parts) or "\\" in relative:
            continue
        candidate = (raw_root / Path(*parts)).resolve()
        try:
            candidate.relative_to(raw_root)
        except ValueError:
            continue
        try:
            if candidate.is_file() and candidate.stat().st_size <= 50 * 1024 * 1024:
                archived.append(source)
        except OSError:
            continue
    return archived


def _reserve_week(week: str) -> tuple[str | None, str | None]:
    now = _now()
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT batch_id,state,updated_at,seed FROM claim_spot_batches WHERE week=?",
            (week,),
        ).fetchone()
        if existing and existing["state"] == "ready":
            connection.commit()
            return None, None
        if existing and existing["state"] == "empty":
            try:
                updated = datetime.fromisoformat(existing["updated_at"].replace("Z", "+00:00"))
                age = (datetime.now(UTC) - updated).total_seconds()
            except (ValueError, TypeError):
                age = 21_601
            if age < 21_600:
                connection.commit()
                return None, None
            batch_id, seed = existing["batch_id"], uuid4().hex
            connection.execute(
                "UPDATE claim_spot_batches SET state='building',seed=?,updated_at=?,error='' WHERE batch_id=?",
                (seed, now, batch_id),
            )
            connection.execute("DELETE FROM claim_spot_items WHERE batch_id=?", (batch_id,))
        elif existing and existing["state"] == "building":
            try:
                updated = datetime.fromisoformat(existing["updated_at"].replace("Z", "+00:00"))
                age = (datetime.now(UTC) - updated).total_seconds()
            except (ValueError, TypeError):
                age = 3601
            if age < 1800:
                connection.commit()
                return None, None
            batch_id, seed = existing["batch_id"], uuid4().hex
            connection.execute(
                "UPDATE claim_spot_batches SET seed=?,updated_at=?,error='' WHERE batch_id=?",
                (seed, now, batch_id),
            )
            connection.execute("DELETE FROM claim_spot_items WHERE batch_id=?", (batch_id,))
        elif existing:
            batch_id, seed = existing["batch_id"], uuid4().hex
            connection.execute(
                "UPDATE claim_spot_batches SET state='building',seed=?,updated_at=?,error='' WHERE batch_id=?",
                (seed, now, batch_id),
            )
            connection.execute("DELETE FROM claim_spot_items WHERE batch_id=?", (batch_id,))
        else:
            batch_id, seed = f"spot-{uuid4().hex[:16]}", uuid4().hex
            connection.execute(
                "INSERT INTO claim_spot_batches(batch_id,week,state,seed,created_at,updated_at) "
                "VALUES(?,?,'building',?,?,?)",
                (batch_id, week, seed, now, now),
            )
        connection.commit()
        return batch_id, seed
    finally:
        connection.close()


def ensure_weekly_claim_sample(week: str | None = None) -> dict:
    """Create one random five-page sample for the ISO week; safe across workers."""
    from core.config import list_wikis, wiki_path
    from core.paths import is_safe_bundle_file
    from services.okf import load_okf_frontmatter

    week = week or current_week()
    batch_id, seed = _reserve_week(week)
    if not batch_id:
        return get_weekly_claim_sample(week)
    try:
        sample: list[dict] = []
        eligible_count = 0
        rng = random.Random(seed)
        for wiki_entry in list_wikis(include_stats=False):
            wiki = str(wiki_entry.get("slug") or "")
            root = wiki_path(wiki, create=False) if wiki else None
            if root is None or not root.is_dir():
                continue
            for path in root.rglob("*.md"):
                if path.name in {"index.md", "log.md", "ingestlater.md"}:
                    continue
                relative = path.relative_to(root)
                if any(part.startswith(".") for part in relative.parts):
                    continue
                if not is_safe_bundle_file(path, root):
                    continue
                try:
                    with path.open("rb") as stream:
                        head = stream.read(65_536).decode("utf-8", errors="replace")
                    metadata = load_okf_frontmatter(head).metadata
                except Exception:
                    continue
                if not isinstance(metadata, dict) or not metadata.get("type"):
                    continue
                sources, reviews = _read_sources_and_reviews(metadata)
                archived = _archived_sources(sources)
                if not archived:
                    continue
                archived_ids = {
                    str(source.get("id") or source["resource"])
                    for source in archived
                }
                reviews = [
                    review for review in reviews
                    if archived_ids.intersection(review.get("source_ids", []))
                ]
                # Keep cited originals from pre-existing reports first, then
                # bound the snapshot even if a concept lists many raw files.
                reviewed_ids = {
                    source_id for review in reviews for source_id in review.get("source_ids", [])
                }
                archived.sort(
                    key=lambda source: (
                        str(source.get("id") or source["resource"]) not in reviewed_ids,
                        str(source.get("id") or source["resource"]),
                    )
                )
                archived = archived[:25]
                candidate = {
                    "wiki": wiki,
                    "slug": relative.with_suffix("").as_posix(),
                    "title": str(metadata.get("title") or path.stem.replace("-", " ").title()),
                    "sources": archived,
                    "reviews": reviews,
                }
                eligible_count += 1
                if len(sample) < 5:
                    sample.append(candidate)
                else:
                    replacement = rng.randrange(eligible_count)
                    if replacement < 5:
                        sample[replacement] = candidate

        connection = _connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            reservation = connection.execute(
                "SELECT seed,state FROM claim_spot_batches WHERE batch_id=?",
                (batch_id,),
            ).fetchone()
            if not reservation or reservation["seed"] != seed or reservation["state"] != "building":
                connection.commit()
                return get_weekly_claim_sample(week)
            connection.execute("DELETE FROM claim_spot_items WHERE batch_id=?", (batch_id,))
            for item in sample:
                connection.execute(
                    "INSERT OR IGNORE INTO claim_spot_items "
                    "(item_id,batch_id,wiki,slug,title,sources_json,existing_reviews_json) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (
                        f"spot-item-{uuid4().hex[:16]}", batch_id, item["wiki"], item["slug"],
                        item["title"], json.dumps(item["sources"], ensure_ascii=False),
                        json.dumps(item["reviews"], ensure_ascii=False),
                    ),
                )
            state = "ready" if sample else "empty"
            connection.execute(
                "UPDATE claim_spot_batches SET state=?,eligible_count=?,updated_at=? WHERE batch_id=?",
                (state, eligible_count, _now(), batch_id),
            )
            connection.commit()
        finally:
            connection.close()
    except Exception as exc:
        connection = _connect()
        try:
            connection.execute(
                "UPDATE claim_spot_batches SET state='failed',error=?,updated_at=? WHERE batch_id=?",
                (str(exc)[:1000], _now(), batch_id),
            )
            connection.commit()
        finally:
            connection.close()
        raise
    return get_weekly_claim_sample(week)


def get_weekly_claim_sample(week: str | None = None) -> dict:
    week = week or current_week()
    if not isinstance(week, str) or not re.fullmatch(r"\d{4}-W(?:0[1-9]|[1-4]\d|5[0-3])", week):
        raise ValueError("week must use ISO format YYYY-Www")
    connection = _connect()
    try:
        batch = connection.execute(
            "SELECT * FROM claim_spot_batches WHERE week=?", (week,),
        ).fetchone()
        if not batch:
            return {"week": week, "state": "not_started", "eligible_count": 0, "items": []}
        rows = connection.execute(
            "SELECT * FROM claim_spot_items WHERE batch_id=? ORDER BY wiki,slug",
            (batch["batch_id"],),
        ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["sources"] = json.loads(item.pop("sources_json"))
            item["existing_reviews"] = json.loads(item.pop("existing_reviews_json"))
            items.append(item)
        counts = {outcome: sum(item["outcome"] == outcome for item in items) for outcome in OUTCOMES}
        conclusive = sum(counts[key] for key in ("supported", "mismatch_already_flagged", "mismatch_unflagged"))
        mismatches = counts["mismatch_already_flagged"] + counts["mismatch_unflagged"]
        return {
            "week": batch["week"], "batch_id": batch["batch_id"], "state": batch["state"],
            "seed": batch["seed"], "eligible_count": batch["eligible_count"],
            "created_at": batch["created_at"], "updated_at": batch["updated_at"],
            "error": batch["error"], "items": items, "counts": counts,
            "reviewed": sum(item["outcome"] in OUTCOMES for item in items),
            "unflagged_share": counts["mismatch_unflagged"] / conclusive if conclusive else None,
            "unflagged_mismatch_share": counts["mismatch_unflagged"] / mismatches if mismatches else None,
        }
    finally:
        connection.close()


def record_weekly_claim_result(
    item_id: str,
    *,
    outcome: str,
    claim_locator: str,
    reviewed_by: str,
    notes: str = "",
    existing_review_id: str = "",
    claim: str = "",
    reason: str = "",
    source_ids: list[str] | None = None,
    verdict: str = "",
    confidence: float | None = None,
    quote: str = "",
    claim_date: str | None = None,
) -> dict:
    """Persist a human finding and open a review for newly found mismatches."""
    if not isinstance(outcome, str) or outcome not in OUTCOMES:
        raise ValueError(f"outcome must be one of: {', '.join(sorted(OUTCOMES))}")
    if source_ids is not None and (
        not isinstance(source_ids, list)
        or any(not isinstance(value, str) for value in source_ids)
    ):
        raise ValueError("source_ids must be a list of source IDs")
    if not isinstance(claim_locator, str) or not isinstance(notes, str) or not isinstance(reviewed_by, str):
        raise ValueError("claim_locator, notes, and reviewed_by must be strings")
    claim_locator = " ".join(claim_locator.split())[:500]
    notes = " ".join(notes.split())[:2000]
    reviewed_by = " ".join(reviewed_by.split())[:200]
    if not reviewed_by.startswith(("human:", "agent:", "api:")):
        reviewed_by = f"human:{reviewed_by}"
    if not claim_locator or not reviewed_by:
        raise ValueError("claim_locator and reviewed_by are required")

    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT i.*,b.week FROM claim_spot_items i JOIN claim_spot_batches b USING(batch_id) "
            "WHERE i.item_id=?",
            (item_id,),
        ).fetchone()
        if not row:
            raise ValueError("Spot-check sample item not found")
        item = dict(row)
        sources = json.loads(item["sources_json"])
        verification = None
        if verdict:
            from core.config import RAW_DIR, slugify_wiki
            from services.claim_verification import evaluate_claim_spot_check

            wiki_raw = RAW_DIR / slugify_wiki(item["wiki"])
            raw_paths = [
                wiki_raw / Path(str(src.get("resource") or "")).name
                for src in sources
                if src.get("resource")
            ]
            verification = evaluate_claim_spot_check(
                verdict=verdict,
                confidence=confidence,
                quote=quote,
                raw_paths=raw_paths,
                claim_date=claim_date,
            )
            if verification["needs_review"]:
                tag = f"[needs_review: {', '.join(verification['review_reasons'])}]"
                notes = f"{notes} {tag}".strip()[:2000]
        existing_reviews = json.loads(item["existing_reviews_json"])
        source_lookup = {str(source.get("id") or source["resource"]): source for source in sources}
        existing_review_id = str(existing_review_id or "")
        if outcome == "mismatch_already_flagged":
            known = {review["id"] for review in existing_reviews if review.get("id")}
            if existing_review_id not in known:
                raise ValueError("Select a review ID that existed when this weekly sample was created")
        new_review_id = ""
        if outcome == "mismatch_unflagged":
            if not claim or not reason:
                raise ValueError("A claim and reason are required to flag a newly found mismatch")
            selected = source_ids or []
            if not selected or any(value not in source_lookup for value in selected):
                raise ValueError("source_ids must include one or more archived source IDs from this sample")
            from services.source_reviews import flag_source_review
            finding, _created = flag_source_review(
                item["wiki"], item["slug"], claim=claim, reason=reason,
                source_ids=selected, flagged_by=reviewed_by,
            )
            new_review_id = str(finding["id"])
        connection.execute(
            "UPDATE claim_spot_items SET outcome=?,claim_locator=?,notes=?,existing_review_id=?,"
            "new_review_id=?,reviewed_by=?,reviewed_at=?,"
            "verdict=?,confidence=?,quote=?,quote_grounded=?,claim_date=?,date_status=?,needs_review=?,review_reasons_json=? "
            "WHERE item_id=?",
            (
                outcome, claim_locator, notes, existing_review_id if outcome == "mismatch_already_flagged" else "",
                new_review_id, reviewed_by, _now(),
                verification["verdict"] if verification else "",
                verification["confidence"] if verification else None,
                quote[:2000] if quote else "",
                (1 if verification["quote_grounded"] else 0) if verification and verification["quote_grounded"] is not None else None,
                str(claim_date or "")[:64],
                verification["date_check"]["status"] if verification and verification["date_check"] else "",
                1 if (verification and verification["needs_review"]) else 0,
                json.dumps(verification["review_reasons"]) if verification else "[]",
                item_id,
            ),
        )
        connection.commit()
    finally:
        connection.close()
    sample = get_weekly_claim_sample(item["week"])
    if verification is not None:
        sample["verification"] = verification
    return sample
