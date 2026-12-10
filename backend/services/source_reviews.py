# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Claim-to-source discrepancy reports and human-review queue."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4
import os

import frontmatter

from core.file_locks import lock_path


def _write_post(path: Path, post) -> None:
    """Atomically replace a page while its caller holds the page lock."""
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(frontmatter.dumps(post), encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _now_utc() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _clean_text(value: Any, field: str, *, required: bool = True) -> str:
    text = " ".join(str(value or "").split())
    if required and not text:
        raise ValueError(f"{field} is required")
    if len(text) > 4000:
        raise ValueError(f"{field} must be 4000 characters or fewer")
    return text


def _page_path(wiki: str, slug: str) -> Path:
    from core.paths import UnsafePathError, safe_page_path

    try:
        path = safe_page_path(wiki, slug)
    except UnsafePathError as exc:
        raise ValueError(str(exc)) from exc
    if not path.is_file():
        raise ValueError(f"Page '{slug}' not found in wiki '{wiki}'")
    return path


def _load_post(path: Path):
    try:
        from services.okf import load_okf_frontmatter
        post = load_okf_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
    except Exception as exc:
        raise ValueError(f"Could not read page frontmatter: {exc}") from exc
    if not isinstance(post.metadata, dict):
        raise ValueError("Page frontmatter must be a YAML mapping")
    return post


def _page_evidence_hash(post) -> str:
    metadata = {key: value for key, value in post.metadata.items() if key != "source_reviews"}
    # YAML reserialization normalizes trailing Markdown newlines; they are
    # formatting, not new evidence that should unlock a review resolution.
    snapshot = json.dumps(metadata, ensure_ascii=False, sort_keys=True, default=str) + "\n" + post.content.rstrip("\r\n")
    return hashlib.sha256(snapshot.encode("utf-8")).hexdigest()


def _source_records_from_metadata(metadata: dict[str, Any]) -> list[dict[str, Any]]:
    from services.sources import normalize_sources

    records = metadata.get("sources")
    if not records and metadata.get("resource"):
        records = [{"resource": metadata["resource"], "title": metadata.get("title", "Source")}]
    try:
        return normalize_sources(records)
    except ValueError:
        return []


def _source_records(post) -> list[dict[str, Any]]:
    return _source_records_from_metadata(post.metadata)


def _normalize_source_ids(post, source_ids: Any) -> list[str]:
    if source_ids is None:
        source_ids = []
    if isinstance(source_ids, str):
        source_ids = [source_ids]
    if not isinstance(source_ids, list) or any(not isinstance(value, str) for value in source_ids):
        raise ValueError("source_ids must be a list of source IDs or resources")
    available = _source_records(post)
    lookup = {str(source.get("id") or source["resource"]): source for source in available}
    lookup.update({str(source["resource"]): source for source in available})
    normalized: list[str] = []
    for identifier in source_ids:
        key = identifier.strip()
        if key not in lookup:
            raise ValueError(f"Source '{key}' is not recorded on this page")
        source_id = str(lookup[key].get("id") or lookup[key]["resource"])
        if source_id not in normalized:
            normalized.append(source_id)
    return normalized


def flag_source_review(
    wiki: str,
    slug: str,
    *,
    claim: str,
    reason: str,
    source_ids: Any = None,
    flagged_by: str = "agent",
) -> tuple[dict[str, Any], bool]:
    """Append an evidence-linked discrepancy for later human review."""
    path = _page_path(wiki, slug)
    with lock_path(path):
        return _flag_source_review_locked(
            path, claim=claim, reason=reason, source_ids=source_ids, flagged_by=flagged_by,
        )


def _flag_source_review_locked(
    path: Path, *, claim: str, reason: str, source_ids: Any, flagged_by: str,
) -> tuple[dict[str, Any], bool]:
    post = _load_post(path)
    claim_text = _clean_text(claim, "claim")
    reason_text = _clean_text(reason, "reason")
    references = _normalize_source_ids(post, source_ids)
    records = post.metadata.get("source_reviews") or []
    if not isinstance(records, list) or any(not isinstance(item, dict) for item in records):
        raise ValueError("source_reviews frontmatter must be a list of mappings")

    for record in records:
        if (
            record.get("status") == "needs_human_review"
            and record.get("claim", "").casefold() == claim_text.casefold()
            and record.get("source_ids", []) == references
        ):
            return record, False

    entry = {
        "id": f"review-{uuid4().hex[:16]}",
        "status": "needs_human_review",
        "claim": claim_text,
        "reason": reason_text,
        "source_ids": references,
        "flagged_at": _now_utc(),
        "flagged_by": _clean_text(flagged_by, "flagged_by"),
        "page_content_hash_at_flag": _page_evidence_hash(post),
    }
    records.append(entry)
    post.metadata["source_reviews"] = records
    _write_post(path, post)
    return entry, True


def resolve_source_review(
    wiki: str,
    slug: str,
    review_id: str,
    *,
    resolution: str,
    resolved_by: str,
    resolution_type: str = "corrected",
    source_ids: Any = None,
) -> dict[str, Any]:
    """Close a discrepancy only after the page was changed and evidence is linked."""
    path = _page_path(wiki, slug)
    with lock_path(path):
        return _resolve_source_review_locked(
            path, review_id, resolution=resolution, resolved_by=resolved_by,
            resolution_type=resolution_type, source_ids=source_ids,
        )


def _resolve_source_review_locked(
    path: Path, review_id: str, *, resolution: str, resolved_by: str,
    resolution_type: str, source_ids: Any,
) -> dict[str, Any]:
    post = _load_post(path)
    resolution_text = _clean_text(resolution, "resolution")
    reviewer = _clean_text(resolved_by, "resolved_by")
    if resolution_type not in {"corrected", "qualified", "source_updated"}:
        raise ValueError("resolution_type must be corrected, qualified, or source_updated")
    evidence_ids = _normalize_source_ids(post, source_ids)
    if not evidence_ids:
        raise ValueError("At least one recorded source ID is required to resolve a discrepancy")
    records = post.metadata.get("source_reviews") or []
    if not isinstance(records, list):
        raise ValueError("source_reviews frontmatter must be a list")
    for record in records:
        if isinstance(record, dict) and record.get("id") == review_id:
            if record.get("status") == "resolved":
                raise ValueError("Source review is already resolved")
            current_hash = _page_evidence_hash(post)
            if current_hash == record.get("page_content_hash_at_flag"):
                raise ValueError("Update the page content or source records using verified evidence before resolving this discrepancy")
            record.update({
                "status": "resolved",
                "resolution": resolution_text,
                "resolution_type": resolution_type,
                "resolution_source_ids": evidence_ids,
                "resolved_at": _now_utc(),
                "resolved_by": reviewer,
            })
            post.metadata["source_reviews"] = records
            _write_post(path, post)
            return record
    raise ValueError(f"Source review '{review_id}' not found")


def list_source_reviews(
    wiki: str = "all", *, status: str = "needs_human_review", limit: int = 100, offset: int = 0,
) -> dict[str, Any]:
    """Return a paginated queue of source discrepancy records across wikis."""
    from core.config import list_wikis, wiki_path
    from core.paths import is_safe_bundle_file

    if status not in {"needs_human_review", "resolved", "all"}:
        raise ValueError("status must be needs_human_review, resolved, or all")
    limit = min(max(int(limit), 1), 500)
    offset = max(int(offset), 0)
    selected = list_wikis(include_stats=False) if wiki in ("all", "__all__") else [{"slug": wiki}]
    records: list[dict[str, Any]] = []
    for wiki_record in selected:
        wiki_slug = str(wiki_record.get("slug", ""))
        root = wiki_path(wiki_slug, create=False) if wiki_slug else None
        if root is None or not root.is_dir():
            continue
        for path in sorted(root.rglob("*.md")):
            if path.name in {"index.md", "log.md", "ingestlater.md"}:
                continue
            relative = path.relative_to(root)
            if any(part.startswith(".") for part in relative.parts) or not is_safe_bundle_file(path, root):
                continue
            try:
                with path.open("rb") as stream:
                    head = stream.read(65_536).decode("utf-8", errors="replace")
                match = re.match(r"\A---\s*\n(.*?)\n---(?:\s*\n|\Z)", head, re.DOTALL)
                if not match:
                    continue
                from services.okf import load_okf_yaml
                metadata = load_okf_yaml(match.group(1))
            except Exception:
                continue
            if not isinstance(metadata, dict):
                continue
            findings = metadata.get("source_reviews") or []
            if not isinstance(findings, list):
                continue
            source_records = _source_records_from_metadata(metadata)
            source_lookup = {str(source.get("id") or source["resource"]): source for source in source_records}
            for finding in findings:
                if not isinstance(finding, dict):
                    continue
                if status != "all" and finding.get("status") != status:
                    continue
                linked_sources = [source_lookup[item] for item in finding.get("source_ids", []) if item in source_lookup]
                records.append({
                    **finding,
                    "wiki": wiki_slug,
                    "slug": relative.with_suffix("").as_posix(),
                    "title": str(metadata.get("title") or path.stem.replace("-", " ").title()),
                    "sources": linked_sources,
                })
    records.sort(key=lambda item: (item.get("flagged_at", ""), item.get("wiki", ""), item.get("slug", "")), reverse=True)
    return {
        "wiki": wiki,
        "status": status,
        "total": len(records),
        "limit": limit,
        "offset": offset,
        "reviews": records[offset:offset + limit],
    }
