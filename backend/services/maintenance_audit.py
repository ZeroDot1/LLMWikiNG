# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Persisted, daily structural and source-freshness audits for all wikis."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from core.config import DATA_DIR, list_wikis

DB_PATH = DATA_DIR / "maintenance_audits.sqlite3"
AUDIT_INTERVAL = timedelta(hours=24)
LEASE_DURATION = timedelta(hours=3)
_MAX_FINDINGS = 25


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=10000")
        connection.executescript("""
        CREATE TABLE IF NOT EXISTS maintenance_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            last_success TEXT,
            lease_id TEXT,
            lease_until TEXT
        );
        INSERT OR IGNORE INTO maintenance_state(id) VALUES (1);
        CREATE TABLE IF NOT EXISTS maintenance_runs (
            id TEXT PRIMARY KEY,
            started_at TEXT NOT NULL,
            completed_at TEXT,
            status TEXT NOT NULL,
            error TEXT
        );
        CREATE TABLE IF NOT EXISTS maintenance_results (
            run_id TEXT NOT NULL REFERENCES maintenance_runs(id) ON DELETE CASCADE,
            wiki TEXT NOT NULL,
            summary_json TEXT NOT NULL,
            PRIMARY KEY (run_id, wiki)
        );
        CREATE INDEX IF NOT EXISTS maintenance_runs_completed
            ON maintenance_runs(completed_at DESC);
        """)
        connection.execute("PRAGMA foreign_keys=ON")
    except BaseException:
        connection.close()
        raise
    return connection


def _utcnow() -> datetime:
    return datetime.now(UTC)


def claim_due_audit(now: datetime | None = None) -> str | None:
    """Claim the daily audit across processes using a short SQLite lease."""
    now = now or _utcnow()
    run_id = uuid4().hex
    with closing(_connect()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        state = connection.execute("SELECT * FROM maintenance_state WHERE id=1").fetchone()
        last_success = datetime.fromisoformat(state["last_success"]) if state["last_success"] else None
        lease_until = datetime.fromisoformat(state["lease_until"]) if state["lease_until"] else None
        if (last_success and now - last_success < AUDIT_INTERVAL) or (lease_until and lease_until > now):
            return None
        if lease_until and lease_until <= now and state["lease_id"]:
            connection.execute(
                "UPDATE maintenance_runs SET completed_at=?, status='failed', error=? "
                "WHERE id=? AND status='running'",
                (now.isoformat(), "Background audit lease expired before completion.", state["lease_id"]),
            )
        connection.execute(
            "UPDATE maintenance_state SET lease_id=?, lease_until=? WHERE id=1",
            (run_id, (now + LEASE_DURATION).isoformat()),
        )
        connection.execute(
            "INSERT INTO maintenance_runs(id, started_at, status) VALUES (?, ?, 'running')",
            (run_id, now.isoformat()),
        )
        return run_id


def _summary(lint: dict) -> dict:
    keys = {
        "orphans": "orphan_pages",
        "missing": "missing_page_references",
        "broken_links": "broken_markdown_links",
        "stale": "stale_page_signals",
        "changed_sources": "changed_archived_sources",
        "outdated_citations": "newer_source_date_signals",
        "missing_raw": "missing_archived_sources",
        "missing_type": "missing_okf_type",
        "okf_format_issues": "okf_format_issues",
    }
    result = {
        "issue_count": int(lint.get("issue_count", 0)),
        "concept_count": int(lint.get("concept_count", 0)),
        "counts": {target: len(lint.get(source) or []) for source, target in keys.items()},
        "samples": {},
    }
    for source, target in keys.items():
        result["samples"][target] = [
            str(item.get("slug") or item.get("page_slug") or item.get("filename") or "")[:200]
            for item in (lint.get(source) or [])[:_MAX_FINDINGS]
            if isinstance(item, dict)
        ]
    result["signals_only"] = True
    result["semantic_contradictions_checked"] = False
    return result


def run_due_maintenance_audit() -> dict:
    """Run one serial all-wiki lint pass and persist bounded result summaries."""
    started = _utcnow()
    run_id = claim_due_audit(started)
    if not run_id:
        latest = get_latest_maintenance_audit()
        return {"started": False, **latest}
    connection = _connect()
    try:
        from services.lint import run_lint

        wiki_items = list_wikis(include_stats=False)
        results = []
        for item in wiki_items:
            wiki_slug = str(item.get("slug") or item.get("name") or "")
            if not wiki_slug:
                continue
            connection.execute(
                "UPDATE maintenance_state SET lease_until=? WHERE id=1 AND lease_id=?",
                ((_utcnow() + LEASE_DURATION).isoformat(), run_id),
            )
            connection.commit()
            summary = _summary(run_lint(wiki_slug))
            connection.execute(
                "INSERT OR REPLACE INTO maintenance_results(run_id, wiki, summary_json) VALUES (?, ?, ?)",
                (run_id, wiki_slug, json.dumps(summary, ensure_ascii=False)),
            )
            results.append({"wiki": wiki_slug, **summary})
            connection.commit()
        completed = _utcnow().isoformat()
        connection.execute(
            "UPDATE maintenance_runs SET completed_at=?, status='complete' WHERE id=?",
            (completed, run_id),
        )
        connection.execute(
            "UPDATE maintenance_state SET last_success=?, lease_id=NULL, lease_until=NULL WHERE id=1",
            (completed,),
        )
        connection.execute(
            "DELETE FROM maintenance_runs WHERE completed_at < ? AND status != 'running'",
            ((_utcnow() - timedelta(days=180)).isoformat(),),
        )
        connection.commit()
        return {
            "started": True,
            "run_id": run_id,
            "started_at": started.isoformat(),
            "completed_at": completed,
            "status": "complete",
            "wikis": results,
        }
    except Exception as exc:
        connection.execute(
            "UPDATE maintenance_runs SET completed_at=?, status='failed', error=? WHERE id=?",
            (_utcnow().isoformat(), str(exc)[:1000], run_id),
        )
        connection.execute(
            "UPDATE maintenance_state SET lease_id=NULL, lease_until=NULL WHERE id=1 AND lease_id=?",
            (run_id,),
        )
        connection.commit()
        raise
    finally:
        connection.close()


def get_latest_maintenance_audit(wiki: str | None = None) -> dict:
    """Return the latest completed daily audit, optionally for one wiki."""
    with closing(_connect()) as connection:
        run = connection.execute(
            "SELECT id, started_at, completed_at, status, error FROM maintenance_runs "
            "WHERE status='complete' ORDER BY completed_at DESC LIMIT 1"
        ).fetchone()
        if not run:
            return {"status": "not_run", "interval_hours": 24, "wikis": []}
        query = (
            "SELECT wiki, summary_json FROM maintenance_results WHERE run_id=?"
            + (" AND wiki=?" if wiki else "") + " ORDER BY wiki"
        )
        params = (run["id"], wiki) if wiki else (run["id"],)
        results = [
            {"wiki": row["wiki"], **json.loads(row["summary_json"])}
            for row in connection.execute(query, params)
        ]
        return {
            "status": run["status"], "run_id": run["id"],
            "started_at": run["started_at"], "completed_at": run["completed_at"],
            "interval_hours": 24, "wikis": results,
        }
