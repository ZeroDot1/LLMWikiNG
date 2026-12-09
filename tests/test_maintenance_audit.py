from contextlib import closing
from datetime import UTC, datetime, timedelta


def test_daily_audit_persists_bounded_findings_and_enforces_interval(tmp_path, monkeypatch):
    from services import maintenance_audit

    monkeypatch.setattr(maintenance_audit, "DB_PATH", tmp_path / "maintenance.sqlite3")
    monkeypatch.setattr(
        maintenance_audit, "list_wikis",
        lambda include_stats=False: [{"slug": "main"}, {"slug": "research"}],
    )

    def fake_lint(wiki):
        return {
            "concept_count": 14,
            "issue_count": 3,
            "orphans": [{"slug": "orphaned-concept", "title": "Orphan"}],
            "stale": [{"slug": "old-concept"}],
            "outdated_citations": [{"slug": "dated-concept"}],
            "changed_sources": [], "missing": [], "broken_links": [],
            "missing_raw": [], "missing_type": [], "okf_format_issues": [],
        }

    monkeypatch.setattr("services.lint.run_lint", fake_lint)
    result = maintenance_audit.run_due_maintenance_audit()

    assert result["status"] == "complete"
    assert {item["wiki"] for item in result["wikis"]} == {"main", "research"}
    latest = maintenance_audit.get_latest_maintenance_audit("main")
    assert latest["wikis"][0]["counts"]["orphan_pages"] == 1
    assert latest["wikis"][0]["samples"]["orphan_pages"] == ["orphaned-concept"]
    assert latest["wikis"][0]["semantic_contradictions_checked"] is False

    skipped = maintenance_audit.run_due_maintenance_audit()
    assert skipped["started"] is False
    assert skipped["status"] == "complete"


def test_audit_lease_prevents_parallel_runs(tmp_path, monkeypatch):
    from services import maintenance_audit

    monkeypatch.setattr(maintenance_audit, "DB_PATH", tmp_path / "maintenance.sqlite3")
    now = datetime(2026, 12, 9, tzinfo=UTC)
    first = maintenance_audit.claim_due_audit(now)
    second = maintenance_audit.claim_due_audit(now + timedelta(minutes=5))
    recovered = maintenance_audit.claim_due_audit(
        now + maintenance_audit.LEASE_DURATION + timedelta(minutes=1)
    )

    assert first
    assert second is None
    assert recovered and recovered != first
    with closing(maintenance_audit._connect()) as connection:
        previous = connection.execute(
            "SELECT status, error FROM maintenance_runs WHERE id=?", (first,),
        ).fetchone()
    assert previous["status"] == "failed"
    assert "lease expired" in previous["error"]
